import hashlib

import gdstk
import pytest

import layouts
from gds2palace_mcp import complexity


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def flat_counts(path):
    cell = gdstk.read_gds(path).top_level()[0]
    counts = {}
    for p in cell.get_polygons(include_paths=True):
        if p.datatype == 0:
            counts[p.layer] = counts.get(p.layer, 0) + 1
    return counts


def test_complexity_counts_equal_flattened_counts(via_array_gds, stackup_name):
    r = complexity.check_layout_complexity(via_array_gds, stackup_name)
    assert {l["layer"]: l["polygons"] for l in r["layers"]} == flat_counts(via_array_gds)
    assert r["polygons_read_by_gds2palace"] == 102
    top = r["layers"][0]                              # the via layer dominates, and the hint names it
    assert top["layer"] == 133 and top["share"] > 0.9
    assert any("via arrays" in h and "TopVia2" in h for h in r["hints"])
    assert "no measured polygon limit" in " ".join(r["notes"])


def test_complexity_ports_are_not_counted_as_read(line_gds, stackup_name):
    r = complexity.check_layout_complexity(line_gds, stackup_name)
    assert r["polygons_read_by_gds2palace"] == 2
    assert r["port_layer_polygons"] == {201: 1, 202: 1}
    assert r["hints"] == []                           # too few polygons for any simplification hint
    assert r["size"]["width"] == pytest.approx(960.0)


def test_simplify_merges_vias_and_keeps_one_top_cell(copy_to, via_array_gds, stackup_name):
    source = copy_to(via_array_gds, "vias.gds")
    before_hash = digest(source)
    r = complexity.simplify_layout(source, stackup_name, merge_vias=True, via_merge_size=1.0)
    assert r["output_file"].endswith("vias_simplified.gds")
    via = next(l for l in r["changed_layers"] if l["layer"] == 133)
    assert via["before"] == 100 and via["after"] == 1
    # flattening must not leave the former sub cell behind as a second top-level cell
    assert len(r["top_level_cells"]) == 1
    assert digest(source) == before_hash              # the original is never changed


def test_simplify_flat_via_array_gives_the_same_result(tmp_path, stackup_name):
    path = layouts.via_array(tmp_path / "flat.gds", hierarchical=False)
    r = complexity.simplify_layout(path, stackup_name, merge_vias=True, via_merge_size=1.0)
    assert next(l for l in r["changed_layers"] if l["layer"] == 133)["after"] == 1


def test_simplify_refuses_unsafe_requests(copy_to, via_array_gds, stackup_name):
    source = copy_to(via_array_gds, "vias.gds")
    with pytest.raises(ValueError, match="at least one operation"):
        complexity.simplify_layout(source, stackup_name)
    with pytest.raises(ValueError, match="never overwritten"):
        complexity.simplify_layout(source, stackup_name, output_file=source, merge_vias=True)
    with pytest.raises(ValueError, match="explicit max_hole_area"):
        complexity.simplify_layout(source, stackup_name, fill_cutouts=True)


def test_complexity_reports_stacked_edges(tmp_path, stackup_name):
    # gds2palace issue 131: an octagon drawn the same on Metal3, TopMetal1 and TopMetal2
    r = complexity.check_layout_complexity(layouts.stacked_octagon(tmp_path / "octagon.gds"), stackup_name)
    stacked = r["stacked_edges"]
    assert stacked["edges"] == 24 and stacked["not_axis_parallel"] == 12      # 8 edges per layer, 4 of them 45 deg
    assert {l["name"] for l in stacked["layers"]} == {"Metal3", "TopMetal1", "TopMetal2"}
    assert all(len(l["examples"]) == 3 for l in stacked["layers"])
    assert any("24 conductor edges lie on one line" in h and "12 of them not axis-parallel" in h for h in r["hints"])


@pytest.mark.parametrize("layers, grow", [((layouts.METAL3,), 0.0),                       # one layer: 2 heights
                                          ((layouts.METAL3, layouts.TOPMETAL2), 0.01)])   # 10 nm apart
def test_complexity_no_stacked_edges(tmp_path, stackup_name, layers, grow):
    path = layouts.stacked_octagon(tmp_path / "octagon.gds", layers=layers, grow=grow)
    r = complexity.check_layout_complexity(path, stackup_name)
    assert r["stacked_edges"] == {"edges": 0, "not_axis_parallel": 0, "layers": []}
    assert not any("on one line" in h for h in r["hints"])


def test_find_stacked_edges_rule():
    up, mid, low = (195.1, 198.1), (190.3, 192.3), (186.9, 187.4)       # TopMetal2, TopMetal1, Metal3
    on_line = [((0, 0), (10, 10), up), ((5, 5), (20, 20), mid)]           # two layers, overlapping on one 45 deg line
    assert find(on_line) == {0, 1}
    assert find([((0, 0), (10, 10), up), ((10, 10), (20, 20), mid)]) == set()       # end to end: no overlap
    assert find([((0, 0), (10, 10), up), ((0, 0.01), (10, 10.01), mid)]) == set()   # parallel, 7 nm apart
    assert find([((0, 0), (10, 0), up), ((10, 0), (0, 0), up)]) == set()            # one layer: 2 heights
    sheet = (198.1, 198.1)                                                          # a sheet on TopMetal2's top
    assert find([((0, 0), (10, 0), up), ((0, 0), (10, 0), sheet)]) == set()
    # a long row: the edge in the middle overlaps two others, the outer ones overlap only it
    row = [((0, 0), (10, 0), low), ((8, 0), (30, 0), up), ((28, 0), (40, 0), mid), ((50, 0), (60, 0), low)]
    assert find(row) == {0, 1, 2}


def find(edges):
    return complexity.find_stacked_edges(edges, 1e-3)


def test_find_stacked_edges_agrees_with_gds2palace():
    """Same edges as gds2palace's own find_stacked_edges() (0.13.3), which compares every pair on a line."""
    util = pytest.importorskip("gds2palace.util_simulation_setup")
    if not hasattr(util, "find_stacked_edges"):
        pytest.skip("gds2palace before 0.13.3")
    import random
    rng = random.Random(131)
    heights = [(186.9, 187.4), (190.3, 192.3), (195.1, 198.1), (198.1, 198.1)]
    edges = []
    for _ in range(400):       # edges on a few shared lines (axis-parallel and 45 deg), random extents and layers
        a, b = sorted(rng.choice(range(0, 50, 5)) for _ in range(2))
        if a == b:
            continue
        line = rng.choice(range(6))
        p0, p1 = [((t, line * 7.0) if line < 2 else (line * 7.0, t) if line < 4 else (t, t + line)) for t in (a, b)]
        edges.append((p0, p1, rng.choice(heights)))
    curves, back = [], []
    for i, (p0, p1, (z0, z1)) in enumerate(edges):
        for z in sorted({z0, z1}):
            curves.append((len(curves), (*p0, z), (*p1, z)))
            back.append(i)
    expected = {back[k] for k in util.find_stacked_edges(curves, 1e-3)}
    assert expected and find(edges) == expected


def test_complexity_reports_ground_plane_openings(ground_gds, stackup_name):
    r = complexity.check_layout_complexity(ground_gds, stackup_name)
    assert r["openings"]["repeated_in_ground_planes"] == 96                 # as measure_holes
    metal1 = next(l for l in r["openings"]["layers"] if l["name"] == "Metal1")
    assert metal1["repeated"] == 96 and metal1["other"] == 1
    assert any("96 repeated openings" in h and "fill_ground_holes" in h for h in r["hints"])


def test_complexity_without_geometry(ground_gds, stackup_name):
    r = complexity.check_layout_complexity(ground_gds, stackup_name, geometry=False)
    assert r["openings"] is None and r["stacked_edges"] is None
    assert not any("openings" in h for h in r["hints"])


def test_complexity_geometry_skipped_above_the_shape_limit(monkeypatch, ground_gds, stackup_name):
    monkeypatch.setattr(complexity, "MAX_SHAPES_FOR_GEOMETRY", 10)
    r = complexity.check_layout_complexity(ground_gds, stackup_name)
    assert r["openings"] is None and r["stacked_edges"] is None
    assert any("not checked: more than 10 shapes" in n for n in r["notes"])


def test_simplify_leaves_contacts_unmerged_by_default(tmp_path, stackup_name):
    path = layouts.contacts(tmp_path / "contacts.gds")
    r = complexity.simplify_layout(path, stackup_name, merge_vias=True)
    changed = {l["layer"]: l for l in r["changed_layers"]}
    assert layouts.CONT not in changed                                       # 16 contacts stay
    assert changed[layouts.VIA1]["before"] == 16 and changed[layouts.VIA1]["after"] == 1
    assert layouts.CONT not in r["via_layers_merged"] and 322 not in r["via_layers_merged"]
    assert any("Contacts not merged: Cont (6)." in n for n in r["notes"])     # 322 has no shapes: not named
    assert any("fill factor" in n for n in r["notes"])


def test_simplify_merges_contacts_on_request(tmp_path, stackup_name):
    path = layouts.contacts(tmp_path / "contacts.gds")
    r = complexity.simplify_layout(path, stackup_name, merge_vias=True, merge_contacts=True)
    changed = {l["layer"]: l for l in r["changed_layers"]}
    assert changed[layouts.CONT]["before"] == 16 and changed[layouts.CONT]["after"] == 1
    assert not any("Contacts not merged" in n for n in r["notes"])


def test_simplify_missing_file(stackup_name, tmp_path):
    with pytest.raises(FileNotFoundError):
        complexity.simplify_layout(str(tmp_path / "missing.gds"), stackup_name, merge_vias=True)
