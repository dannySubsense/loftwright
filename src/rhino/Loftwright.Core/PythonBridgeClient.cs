using System.Diagnostics;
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
    public PythonBridgeClient(
        string? pythonExecutable = null,
        TimeSpan? timeout = null,
        string? workingDirectory = null,
        IReadOnlyDictionary<string, string>? environment = null)
    {
        PythonExecutable = string.IsNullOrWhiteSpace(pythonExecutable)
            ? Environment.GetEnvironmentVariable("LOFTWRIGHT_PYTHON") ?? DefaultPython()
            : pythonExecutable;
        Timeout = timeout ?? TimeSpan.FromSeconds(ReadTimeoutSeconds());
        WorkingDirectory = workingDirectory
            ?? Environment.GetEnvironmentVariable("LOFTWRIGHT_ROOT")
            ?? Directory.GetCurrentDirectory();
        EnvironmentOverrides = environment ?? new Dictionary<string, string>();
    }

    public string PythonExecutable { get; }
    public TimeSpan Timeout { get; }
    public string WorkingDirectory { get; }
    public IReadOnlyDictionary<string, string> EnvironmentOverrides { get; }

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
        var start = new ProcessStartInfo
        {
            FileName = PythonExecutable,
            WorkingDirectory = WorkingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        start.ArgumentList.Add("-m");
        start.ArgumentList.Add("loftwright");
        foreach (var argument in loftwrightArgs)
        {
            start.ArgumentList.Add(argument);
        }

        foreach (var pair in EnvironmentOverrides)
        {
            start.Environment[pair.Key] = pair.Value;
        }

        var pythonPath = Environment.GetEnvironmentVariable("PYTHONPATH");
        var srcPath = Path.Combine(WorkingDirectory, "src");
        if (Directory.Exists(srcPath))
        {
            start.Environment["PYTHONPATH"] = string.IsNullOrWhiteSpace(pythonPath)
                ? srcPath
                : srcPath + Path.PathSeparator + pythonPath;
        }

        using var process = new Process { StartInfo = start };
        var stdout = new StringBuilder();
        var stderr = new StringBuilder();
        process.OutputDataReceived += (_, eventArgs) =>
        {
            if (eventArgs.Data is not null)
            {
                stdout.AppendLine(eventArgs.Data);
            }
        };
        process.ErrorDataReceived += (_, eventArgs) =>
        {
            if (eventArgs.Data is not null)
            {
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
        if (!process.WaitForExit((int)Math.Clamp(Timeout.TotalMilliseconds, 1, int.MaxValue)))
        {
            try
            {
                process.Kill(entireProcessTree: true);
            }
            catch (InvalidOperationException)
            {
            }

            throw new PythonBridgeException(
                $"Python bridge timed out after {Timeout.TotalSeconds:0} s.",
                -1,
                stdout.ToString(),
                stderr.ToString());
        }

        process.WaitForExit();
        var outText = stdout.ToString().Trim();
        var errText = stderr.ToString().Trim();
        if (process.ExitCode != 0)
        {
            var message = TryReadError(errText) ?? TryReadError(outText) ?? errText;
            if (string.IsNullOrWhiteSpace(message))
            {
                message = $"Python bridge exited with code {process.ExitCode}.";
            }

            throw new PythonBridgeException(message, process.ExitCode, outText, errText);
        }

        if (string.IsNullOrWhiteSpace(outText))
        {
            throw new PythonBridgeException("Python bridge returned empty stdout.", process.ExitCode, outText, errText);
        }

        try
        {
            using var parsed = JsonDocument.Parse(outText);
        }
        catch (JsonException ex)
        {
            throw new PythonBridgeException($"Python bridge returned invalid JSON: {ex.Message}", process.ExitCode, outText, errText);
        }

        return outText;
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
            return null;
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
        return double.TryParse(raw, out var seconds) && seconds > 0 ? seconds : 120.0;
    }
}
