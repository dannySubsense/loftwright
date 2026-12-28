using System.Text.Json;
using Loftwright.Core.Contracts;

namespace Loftwright.Core;

/// <summary>
/// Declarative nostalgic "S. S. Rabl" menu loaded from the Python
/// <c>export-rabl-menu</c> contract.
/// </summary>
public sealed class RablMenuModel
{
    public static readonly string[] RequiredActionIds =
    {
        "rabl.diagonals_plan",
        "rabl.fairness_report",
        "rabl.contracted_view_2x",
        "rabl.batten_test",
        "rabl.conic_projection_sections",
        "rabl.offset_table",
        "rabl.fairing_pass_suggestions",
    };

    public RablMenuModel(IReadOnlyList<RablMenuItem> items)
    {
        Items = items;
    }

    public IReadOnlyList<RablMenuItem> Items { get; }

    public static RablMenuModel Load(string json)
    {
        using var document = JsonDocument.Parse(json);
        if (document.RootElement.ValueKind != JsonValueKind.Array)
        {
            throw new InvalidOperationException("Rabl menu JSON must be an array.");
        }

        var items = ContractJson.Deserialize<List<RablMenuItem>>(json);
        Validate(items);
        return new RablMenuModel(items);
    }

    public static RablMenuModel LoadFile(string path) => Load(File.ReadAllText(path));

    public static void Validate(IReadOnlyList<RablMenuItem> items)
    {
        if (items.Count != RequiredActionIds.Length)
        {
            throw new InvalidOperationException(
                $"Rabl menu must contain {RequiredActionIds.Length} items, got {items.Count}.");
        }

        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (var i = 0; i < items.Count; i++)
        {
            var item = items[i];
            if (string.IsNullOrWhiteSpace(item.ActionId) ||
                string.IsNullOrWhiteSpace(item.Label) ||
                string.IsNullOrWhiteSpace(item.Description))
            {
                throw new InvalidOperationException($"Rabl menu item {i} is missing action_id, label, or description.");
            }

            if (!seen.Add(item.ActionId))
            {
                throw new InvalidOperationException($"duplicate Rabl action_id {item.ActionId}.");
            }

            if (!string.Equals(item.ActionId, RequiredActionIds[i], StringComparison.Ordinal))
            {
                throw new InvalidOperationException(
                    $"Rabl menu item {i} must be {RequiredActionIds[i]}, got {item.ActionId}.");
            }
        }

        if (!items.Any(item => item.Contracted))
        {
            throw new InvalidOperationException("Rabl menu must include a contracted-view action.");
        }
    }
}
