using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using Loftwright.Core.Contracts;

namespace Loftwright.Core;

public sealed class PythonBridgeException : Exception
{
    public PythonBridgeException(string message, int exitCode, string stdout, string stderr)
        : base(message)
    {
        ExitCode = exitCode;
        Stdout = stdout;
        Stderr = stderr;
    }

    public int ExitCode { get; }
    public string Stdout { get; }
    public string Stderr { get; }
}

/// <summary>
/// Safe subprocess runner for <c>python -m loftwright</c>. Arguments are
/// passed through <see cref="ProcessStartInfo.ArgumentList"/> with no shell.
/// </summary>
public sealed class PythonBridgeClient
{
    public const int DefaultMaxStdoutChars = 4 * 1024 * 1024;
    public const int DefaultMaxStderrChars = 1 * 1024 * 1024;

    public PythonBridgeClient(
        string? pythonExecutable = null,
        TimeSpan? timeout = null,
        string? workingDirectory = null,
        IReadOnlyDictionary<string, string>? environment = null,
        int maxStdoutChars = DefaultMaxStdoutChars,
        int maxStderrChars = DefaultMaxStderrChars)
    {
        PythonExecutable = string.IsNullOrWhiteSpace(pythonExecutable)
            ? Environment.GetEnvironmentVariable("LOFTWRIGHT_PYTHON") ?? DefaultPython()
            : pythonExecutable;
        Timeout = timeout ?? TimeSpan.FromSeconds(ReadTimeoutSeconds());
        WorkingDirectory = workingDirectory
            ?? Environment.GetEnvironmentVariable("LOFTWRIGHT_ROOT")
            ?? Directory.GetCurrentDirectory();
        EnvironmentOverrides = environment ?? new Dictionary<string, string>();
        MaxStdoutChars = maxStdoutChars > 0 ? maxStdoutChars : DefaultMaxStdoutChars;
        MaxStderrChars = maxStderrChars > 0 ? maxStderrChars : DefaultMaxStderrChars;
    }

    public string PythonExecutable { get; }
    public TimeSpan Timeout { get; }
    public string WorkingDirectory { get; }
    public IReadOnlyDictionary<string, string> EnvironmentOverrides { get; }
    public int MaxStdoutChars { get; }
    public int MaxStderrChars { get; }

    public IReadOnlyList<RablMenuItem> ExportRablMenu()
    {
        var json = Run("export-rabl-menu");
        return RablMenuModel.Load(json).Items;
    }

    public InspectionResult Inspect(string store, string revisionId)
    {
        var json = Run("inspect", "--store", store, "--revision", revisionId);
        return ContractJson.Deserialize<InspectionResult>(json);
    }

    public StagedProposal Propose(string store, string revisionId, string overridesJson, string? reason = null)
    {
        var args = new List<string>
        {
            "propose",
            "--store",
            store,
            "--revision",
            revisionId,
            "--overrides-json",
            overridesJson,
        };
        if (!string.IsNullOrWhiteSpace(reason))
        {
            args.Add("--reason");
            args.Add(reason);
        }

        return ContractJson.Deserialize<StagedProposal>(Run(args.ToArray()));
    }

    public AcceptResult Accept(string store, string proposalFile)
    {
        var json = Run("accept", "--store", store, "--proposal-file", proposalFile);
        return ContractJson.Deserialize<AcceptResult>(json);
    }

    public RablLinesBundle RablLines(string store, string revisionId, bool contracted = false)
    {
        var args = new List<string> { "rabl-lines", "--store", store, "--revision", revisionId };
        if (contracted)
        {
            args.Add("--contracted");
        }

        return ContractJson.Deserialize<RablLinesBundle>(Run(args.ToArray()));
    }

    public string Run(params string[] loftwrightArgs)
    {
        var arguments = new List<string> { "-m", "loftwright" };
        arguments.AddRange(loftwrightArgs);
        var result = RunPython(arguments);
        if (result.ExitCode != 0)
        {
            var message = TryReadError(result.Stderr) ?? TryReadError(result.Stdout) ?? result.Stderr;
            if (string.IsNullOrWhiteSpace(message))
            {
                message = $"Python bridge exited with code {result.ExitCode}.";
            }

            throw new PythonBridgeException(message, result.ExitCode, result.Stdout, result.Stderr);
        }

        if (string.IsNullOrWhiteSpace(result.Stdout))
        {
            throw new PythonBridgeException("Python bridge returned empty stdout.", result.ExitCode, result.Stdout, result.Stderr);
        }

        try
        {
            using var parsed = JsonDocument.Parse(result.Stdout);
        }
        catch (JsonException ex)
        {
            throw new PythonBridgeException(
                $"Python bridge returned invalid JSON: {ex.Message}",
                result.ExitCode,
                result.Stdout,
                result.Stderr);
        }

        return result.Stdout;
    }

    public PythonProcessResult RunPython(IReadOnlyList<string> pythonArguments)
    {
        var start = CreateStartInfo(pythonArguments);
        using var process = new Process { StartInfo = start };
        var stdout = new StringBuilder();
        var stderr = new StringBuilder();
        var bufferLock = new object();
        var stdoutOverflow = false;
        var stderrOverflow = false;

        process.OutputDataReceived += (_, eventArgs) =>
        {
            if (eventArgs.Data is null)
            {
                return;
            }

            lock (bufferLock)
            {
                if (stdoutOverflow)
                {
                    return;
                }

                if (stdout.Length + eventArgs.Data.Length + Environment.NewLine.Length > MaxStdoutChars)
                {
                    stdoutOverflow = true;
                    TryKill(process);
                    return;
                }

                stdout.AppendLine(eventArgs.Data);
            }
        };
        process.ErrorDataReceived += (_, eventArgs) =>
        {
            if (eventArgs.Data is null)
            {
                return;
            }

            lock (bufferLock)
            {
                if (stderrOverflow)
                {
                    return;
                }

                if (stderr.Length + eventArgs.Data.Length + Environment.NewLine.Length > MaxStderrChars)
                {
                    stderrOverflow = true;
                    TryKill(process);
                    return;
                }

                stderr.AppendLine(eventArgs.Data);
            }
        };

        try
        {
            if (!process.Start())
            {
                throw new PythonBridgeException("failed to start the Python bridge.", -1, "", "");
            }
        }
        catch (Exception ex) when (ex is not PythonBridgeException)
        {
            throw new PythonBridgeException($"failed to start '{PythonExecutable}': {ex.Message}", -1, "", "");
        }

        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        var timeoutMs = (int)Math.Clamp(Timeout.TotalMilliseconds, 1, int.MaxValue);
        if (!process.WaitForExit(timeoutMs))
        {
            TryKill(process);
            process.WaitForExit(5000);
            TryCancelReads(process);
            process.WaitForExit(5000);
            throw new PythonBridgeException(
                $"Python bridge timed out after {Timeout.TotalSeconds:0} s.",
                -1,
                Snapshot(stdout, bufferLock),
                Snapshot(stderr, bufferLock));
        }

        process.WaitForExit();
        TryCancelReads(process);

        bool overflowOut;
        bool overflowErr;
        string outText;
        string errText;
        lock (bufferLock)
        {
            overflowOut = stdoutOverflow;
            overflowErr = stderrOverflow;
            outText = stdout.ToString().Trim();
            errText = stderr.ToString().Trim();
        }

        if (overflowOut || overflowErr)
        {
            var stream = overflowOut ? "stdout" : "stderr";
            var cap = overflowOut ? MaxStdoutChars : MaxStderrChars;
            throw new PythonBridgeException(
                $"Python bridge {stream} exceeded the configured cap of {cap} characters.",
                process.HasExited ? process.ExitCode : -1,
                outText,
                errText);
        }

        return new PythonProcessResult(process.ExitCode, outText, errText);
    }

    internal ProcessStartInfo CreateStartInfo(IReadOnlyList<string> pythonArguments)
    {
        var start = new ProcessStartInfo
        {
            FileName = PythonExecutable,
            WorkingDirectory = WorkingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        foreach (var argument in pythonArguments)
        {
            start.ArgumentList.Add(argument);
        }

        foreach (var pair in EnvironmentOverrides)
        {
            start.Environment[pair.Key] = pair.Value;
        }

        start.Environment.TryGetValue("PYTHONPATH", out var pythonPath);
        var srcPath = Path.Combine(WorkingDirectory, "src");
        if (Directory.Exists(srcPath))
        {
            start.Environment["PYTHONPATH"] = MergePythonPath(srcPath, pythonPath);
        }

        return start;
    }

    internal static string MergePythonPath(string srcPath, string? existing)
    {
        if (string.IsNullOrWhiteSpace(existing))
        {
            return srcPath;
        }

        var parts = existing.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Any(part => string.Equals(part, srcPath, StringComparison.Ordinal)))
        {
            return existing;
        }

        return srcPath + Path.PathSeparator + existing;
    }

    private static string Snapshot(StringBuilder builder, object bufferLock)
    {
        lock (bufferLock)
        {
            return builder.ToString().Trim();
        }
    }

    private static void TryKill(Process process)
    {
        try
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
            }
        }
        catch (InvalidOperationException)
        {
        }
        catch (NotSupportedException)
        {
        }
    }

    private static void TryCancelReads(Process process)
    {
        try
        {
            process.CancelOutputRead();
        }
        catch (InvalidOperationException)
        {
        }

        try
        {
            process.CancelErrorRead();
        }
        catch (InvalidOperationException)
        {
        }
    }

    private static string? TryReadError(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return null;
        }

        try
        {
            var payload = ContractJson.Deserialize<CliErrorPayload>(text);
            return string.IsNullOrWhiteSpace(payload.Error) ? null : payload.Error;
        }
        catch (JsonException)
        {
            var line = text.Split('\n').Select(item => item.Trim()).LastOrDefault(item => item.StartsWith("{", StringComparison.Ordinal));
            if (line is null)
            {
                return null;
            }

            try
            {
                var payload = ContractJson.Deserialize<CliErrorPayload>(line);
                return string.IsNullOrWhiteSpace(payload.Error) ? null : payload.Error;
            }
            catch (Exception)
            {
                return null;
            }
        }
        catch (InvalidOperationException)
        {
            return null;
        }
    }

    private static string DefaultPython()
    {
        return OperatingSystem.IsWindows() ? "python" : "python3";
    }

    private static double ReadTimeoutSeconds()
    {
        var raw = Environment.GetEnvironmentVariable("LOFTWRIGHT_TIMEOUT_S");
        return double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out var seconds) && seconds > 0
            ? seconds
            : 120.0;
    }
}

public sealed record PythonProcessResult(int ExitCode, string Stdout, string Stderr);
