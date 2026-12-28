namespace Loftwright.Core.Tests;

internal static class FixturePaths
{
    public static string Root
    {
        get
        {
            var dir = AppContext.BaseDirectory;
            var fixtures = Path.Combine(dir, "Fixtures");
            if (Directory.Exists(fixtures))
            {
                return fixtures;
            }

            throw new DirectoryNotFoundException("test fixtures were not copied to the output directory.");
        }
    }

    public static string RablMenu => Path.Combine(Root, "rabl_menu.json");

    public static string SampleStore => Path.Combine(Root, "sample_store");

    public static string RepoRoot
    {
        get
        {
            var current = new DirectoryInfo(AppContext.BaseDirectory);
            while (current is not null)
            {
                if (File.Exists(Path.Combine(current.FullName, "pyproject.toml")) &&
                    Directory.Exists(Path.Combine(current.FullName, "src", "loftwright")))
                {
                    return current.FullName;
                }

                current = current.Parent;
            }

            throw new DirectoryNotFoundException("could not locate the loftwright repository root.");
        }
    }

    public static string PythonExecutable
    {
        get
        {
            var configured = Environment.GetEnvironmentVariable("LOFTWRIGHT_PYTHON");
            if (!string.IsNullOrWhiteSpace(configured))
            {
                return configured;
            }

            var venv = Path.Combine(RepoRoot, ".venv", "bin", "python");
            if (File.Exists(venv))
            {
                return venv;
            }

            var windows = Path.Combine(RepoRoot, ".venv", "Scripts", "python.exe");
            if (File.Exists(windows))
            {
                return windows;
            }

            return OperatingSystem.IsWindows() ? "python" : "python3";
        }
    }
}
