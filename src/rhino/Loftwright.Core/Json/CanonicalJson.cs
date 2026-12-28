using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace Loftwright.Core.Json;

/// <summary>
/// Canonical JSON matching Loftwright Python <c>canonical_json</c>:
/// sorted object keys, compact separators, ASCII escapes, and SHA-256 over UTF-8 bytes.
/// </summary>
public static class CanonicalJson
{
    public static string Serialize(JsonElement element)
    {
        var builder = new StringBuilder();
        Write(builder, element);
        return builder.ToString();
    }

    public static string Sha256Hex(JsonElement element)
    {
        var payload = Encoding.UTF8.GetBytes(Serialize(element));
        var hash = SHA256.HashData(payload);
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    public static string Sha256HexWithoutField(JsonElement element, string fieldName)
    {
        if (element.ValueKind != JsonValueKind.Object)
        {
            throw new InvalidOperationException("Canonical hash payload must be a JSON object.");
        }

        var builder = new StringBuilder();
        builder.Append('{');
        var first = true;
        foreach (var property in element.EnumerateObject().OrderBy(item => item.Name, StringComparer.Ordinal))
        {
            if (property.NameEquals(fieldName))
            {
                continue;
            }

            if (!first)
            {
                builder.Append(',');
            }

            first = false;
            WriteString(builder, property.Name);
            builder.Append(':');
            Write(builder, property.Value);
        }

        builder.Append('}');
        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(builder.ToString()));
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    private static void Write(StringBuilder builder, JsonElement element)
    {
        switch (element.ValueKind)
        {
            case JsonValueKind.Object:
                builder.Append('{');
                var first = true;
                foreach (var property in element.EnumerateObject().OrderBy(item => item.Name, StringComparer.Ordinal))
                {
                    if (!first)
                    {
                        builder.Append(',');
                    }

                    first = false;
                    WriteString(builder, property.Name);
                    builder.Append(':');
                    Write(builder, property.Value);
                }

                builder.Append('}');
                break;
            case JsonValueKind.Array:
                builder.Append('[');
                var index = 0;
                foreach (var item in element.EnumerateArray())
                {
                    if (index++ > 0)
                    {
                        builder.Append(',');
                    }

                    Write(builder, item);
                }

                builder.Append(']');
                break;
            case JsonValueKind.String:
                WriteString(builder, element.GetString() ?? string.Empty);
                break;
            case JsonValueKind.Number:
                builder.Append(FormatNumber(element));
                break;
            case JsonValueKind.True:
                builder.Append("true");
                break;
            case JsonValueKind.False:
                builder.Append("false");
                break;
            case JsonValueKind.Null:
                builder.Append("null");
                break;
            default:
                throw new InvalidOperationException($"Unsupported JSON token {element.ValueKind}.");
        }
    }

    internal static string FormatNumber(JsonElement element)
    {
        // Preserve the original token. Python-written revision.json already
        // uses canonical number spellings, and re-formatting IEEE doubles in
        // C# cannot reliably reproduce CPython's shortest round-trip text.
        // Python canonical JSON still normalizes signed zero.
        var raw = element.GetRawText();
        if (raw == "-0.0")
        {
            return "0.0";
        }

        if (raw == "-0")
        {
            return "0";
        }

        return raw;
    }

    private static void WriteString(StringBuilder builder, string value)
    {
        builder.Append('"');
        foreach (var ch in value)
        {
            switch (ch)
            {
                case '"':
                    builder.Append("\\\"");
                    break;
                case '\\':
                    builder.Append("\\\\");
                    break;
                case '\b':
                    builder.Append("\\b");
                    break;
                case '\f':
                    builder.Append("\\f");
                    break;
                case '\n':
                    builder.Append("\\n");
                    break;
                case '\r':
                    builder.Append("\\r");
                    break;
                case '\t':
                    builder.Append("\\t");
                    break;
                default:
                    if (ch < 0x20 || ch > 0x7E)
                    {
                        builder.Append("\\u");
                        builder.Append(((int)ch).ToString("x4", CultureInfo.InvariantCulture));
                    }
                    else
                    {
                        builder.Append(ch);
                    }

                    break;
            }
        }

        builder.Append('"');
    }
}
