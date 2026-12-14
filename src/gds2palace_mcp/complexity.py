"""Layout complexity estimate and stackup-driven simplification (gds_prepare_for_EM)."""

import os
import time

from .common import captured_output, read_stackup
from .layout import _stackup_layer_roles

# gds2palace's conventional port/thermal layer range (setupEM's default, Preferences > Ports)
PORT_LAYER_RANGE = (201, 299)

# a layer gets a simplification hint from this share of the counted polygons on, and only with
# at least HINT_MIN_POLYGONS polygons: floating fill removal needs that many same-size pieces
# (its fill_mincount default), so fewer can't be fill it would remove
HINT_SHARE = 0.10
HINT_MIN_POLYGONS = 20

# front-end contacts by their stackup names (IHP): simplify_layout leaves them out of merge_vias unless
# merge_contacts is set. Cont and EMITTER_CONTACT sit on Activ; merging them changes the heat path right at the
# device in a thermal model (an HBT's emitter contacts became fewer, larger blocks), and they are no via array
# that slows meshing. A name, not a rule from the stackup: in a PCB stackup the lowest via looks the same.
CONTACT_NAMES = ("CONT", "EMITTER_CONTACT")

# stacked edges: two edges are on one line, and two heights are the same, within this distance (um): metal
# edges of several layers drawn on one line agree to about 1 nm in a real layout (gds2palace issue 131)
STACKED_EDGE_TOLERANCE_UM = 1e-3
# merged layers: a corner point closer than this to the straight line through its neighbours is removed (um), far
# below the 1 nm layout grid; it catches the rounding noise of flattening (1e-14 um)
CORNER_TOLERANCE_UM = 1e-6
# above this many edges of the merged conductor layers (dummy fill), the stacked edge search is skipped
MAX_EDGES_FOR_STACKED = 200000
# above this many conductor shapes (flattened), openings and stacked edges are not computed: merging gets slow
MAX_SHAPES_FOR_GEOMETRY = 100000


def _cell_summary(gds_file, cellname):
    from gds_simplify_for_em import open_gds_cell
    library, cell = open_gds_cell(gds_file, cellname)
    (x0, y0), (x1, y1) = cell.bounding_box()
    tops = [c.name for c in library.top_level()]
    return cell.name, tops, (float(x0), float(y0), float(x1), float(y1))


def _conductor_layers(metals_list, purposelist):
    """[(name, layer number, [datatypes], zmin, zmax)] of the stackup's conductor and sheet layers outside the port
    layer range: a layer with a Datatype is read on that datatype, one without on the datatypes of purposelist."""
    from .common import gds_layer
    lo, hi = PORT_LAYER_RANGE
    layers = []
    for m in metals_list.metals:
        if m.type not in ("CONDUCTOR", "SHEET") or m.zmin is None:
            continue
        number, datatype = gds_layer(m.layernum)
        if lo <= number <= hi:
            continue
        layers.append((m.name, number, [datatype] if datatype is not None else list(purposelist), m.zmin, m.zmax))
    return layers


def _merged_shapes(cell, number, datatypes, tolerance):
    """The cell's shapes on one layer (hierarchy flattened, paths as polygons), merged: a shapely geometry, and the
    number of drawn shapes. The union can leave extra corner points on a straight side, and where it does depends on
    the platform's rounding (the T582 test layout had 2 more Metal5 edges on Windows than on Linux). They can lie
    off the line by rounding noise from flattening (1e-14 um), so simplify(0) keeps some: simplify(tolerance), far
    below the layout grid, removes them, so each straight side is one edge on every platform."""
    import shapely
    from shapely.geometry import Polygon
    shapes = []
    for datatype in datatypes:
        for p in cell.get_polygons(include_paths=True, layer=number, datatype=datatype):
            if len(p.points) >= 3:
                shapes.append(Polygon(p.points).buffer(0))
    return (shapely.unary_union(shapes).simplify(tolerance) if shapes else None), len(shapes)


def _edges(geometry):
    """The straight edges of a merged geometry's outlines and holes: [((x0, y0), (x1, y1))]."""
    if geometry is None or geometry.is_empty:
        return []
    parts = list(geometry.geoms) if hasattr(geometry, "geoms") else [geometry]
    edges = []
    for part in parts:
        if part.geom_type != "Polygon":
            continue
        for ring in [part.exterior, *part.interiors]:
            points = list(ring.coords)
            edges.extend(zip(points[:-1], points[1:]))
    return edges


def _runs(items, key, gap):
    """items sorted by key, split where the key jumps by more than gap"""
    result = []
    for item in sorted(items, key=key):
        if result and key(item) - key(result[-1][-1]) <= gap:
            result[-1].append(item)
        else:
            result.append([item])
    return result


def find_stacked_edges(edges, tolerance):
    """Indices of the edges that lie on one line with edges at other heights: the rule of gds2palace's
    util_simulation_setup.find_stacked_edges() (0.13.3), which refines Elmer thermal meshes there. An edge
    ((x0, y0), (x1, y1), heights) stands for its layer's bottom and top edge; it is stacked when the edges on its
    line that overlap it (by more than tolerance) lie at three or more different heights. A single conductor
    face has two. gds2palace compares every pair of edges on a line; here the edges of a line are swept in order,
    so only overlapping ones are compared (a row of 1000 tiles is not a million pairs)."""
    import math
    items = []
    for index, ((x0, y0), (x1, y1), heights) in enumerate(edges):
        if math.hypot(x1 - x0, y1 - y0) <= tolerance:
            continue
        # one direction per line, from 0.3 to 0.3 + pi as in gds2palace: the wrap is at 17 degrees, an angle that
        # layouts don't use, so edges on one line that differ by rounding don't land on both ends of the range
        direction = (math.atan2(y1 - y0, x1 - x0) - 0.3) % math.pi + 0.3
        dx, dy = math.cos(direction), math.sin(direction)
        t0, t1 = sorted((x0 * dx + y0 * dy, x1 * dx + y1 * dy))
        items.append((direction, dx * y0 - dy * x0, t0, t1, {round(z / tolerance) for z in heights}, index))

    stacked = set()
    for same_direction in _runs(items, lambda item: item[0], 1e-4):
        for line in _runs(same_direction, lambda item: item[1], tolerance):
            if len(line) < 2 or len(set().union(*(item[4] for item in line))) < 3:
                continue
            line.sort(key=lambda item: item[2])
            seen = [set(item[4]) for item in line]       # heights of the edges overlapping each edge, itself included
            active = []                                  # positions in line of the edges not yet passed
            for k, (_, _, t0, t1, heights, _) in enumerate(line):
                active = [j for j in active if line[j][3] - t0 > tolerance]
                for j in active:
                    if min(t1, line[j][3]) - t0 > tolerance:
                        seen[k] |= line[j][4]
                        seen[j] |= heights
                active.append(k)
            stacked.update(item[5] for item, h in zip(line, seen) if len(h) >= 3)
    return stacked


def _stacked_edges(merged, layers, unit_um):
    """Edges of conductor layers on one line with edges of other layers (find_stacked_edges()): each layout edge
    stands for its layer's bottom and top edge. Returns (result dict, note or None)."""
    edges, owner = [], []
    for name, number, _, zmin, zmax in layers:
        for (x0, y0), (x1, y1) in _edges(merged.get(name)):
            p0, p1 = (x0 * unit_um, y0 * unit_um), (x1 * unit_um, y1 * unit_um)
            edges.append((p0, p1, (zmin, zmax)))
            owner.append((name, number))
    if len(edges) > MAX_EDGES_FOR_STACKED:
        return None, (f"Stacked edges not checked: the conductor layers have more than {MAX_EDGES_FOR_STACKED} "
                      "edges (dummy fill?).")

    tol = STACKED_EDGE_TOLERANCE_UM
    per_layer = {}
    for index in sorted(find_stacked_edges(edges, tol)):
        (name, number), (p0, p1, _) = owner[index], edges[index]
        entry = per_layer.setdefault(name, {"name": name, "layer": number, "edges": 0, "not_axis_parallel": 0,
                                            "examples": []})
        entry["edges"] += 1
        if abs(p1[0] - p0[0]) > tol and abs(p1[1] - p0[1]) > tol:
            entry["not_axis_parallel"] += 1
            if len(entry["examples"]) < 3:
                entry["examples"].append([[round(v, 3) for v in p0], [round(v, 3) for v in p1]])
    result = sorted(per_layer.values(), key=lambda e: (-e["not_axis_parallel"], -e["edges"]))
    return {"edges": sum(e["edges"] for e in result),
            "not_axis_parallel": sum(e["not_axis_parallel"] for e in result), "layers": result}, None


def _openings(gds_file, stackup_file, cellname, variable_overrides):
    """Repeated openings in ground planes, from measure_holes(): {"to_fill", "layers"}."""
    from .holes import measure_holes
    measured = measure_holes(gds_file, stackup_file, cellname, variable_overrides=variable_overrides)
    layers = [{"name": l["name"], "layer": l["layer"],
               "repeated": sum(o["count"] for o in l["repeated_openings"]), "other": l["other_openings_total"]}
              for l in measured["layers"] if l["repeated_openings"] or l["other_openings_total"]]
    return {"repeated_in_ground_planes": measured["openings_to_fill"], "layers": layers}


def _geometry_checks(gds_file, stackup_file, cellname, purposelist, variable_overrides):
    """Openings and stacked edges: (openings, stacked_edges, hints, notes)."""
    from .common import read_stackup
    from .ports import _layout
    hints, notes = [], []
    _, _, _, metals_list = read_stackup(stackup_file, variable_overrides)
    layers = _conductor_layers(metals_list, purposelist)
    library, cell, _ = _layout(gds_file, cellname)
    unit_um = library.unit / 1e-6

    merged, shapes = {}, 0
    for name, number, datatypes, _, _ in layers:
        merged[name], n = _merged_shapes(cell, number, datatypes, CORNER_TOLERANCE_UM / unit_um)
        shapes += n
        if shapes > MAX_SHAPES_FOR_GEOMETRY:
            notes.append(f"Openings and stacked edges not checked: more than {MAX_SHAPES_FOR_GEOMETRY} shapes on "
                         "the conductor layers (dummy fill?). remove_floating_fill first, or run measure_holes.")
            return None, None, hints, notes

    openings = _openings(gds_file, stackup_file, cellname, variable_overrides)
    if openings["repeated_in_ground_planes"]:
        names = ", ".join(l["name"] for l in openings["layers"] if l["repeated"])
        hints.append(f"{openings['repeated_in_ground_planes']} repeated openings in ground planes ({names}). Many "
                     "openings make the OCC step of meshing slow (a 0.7 x 0.75 mm chip with 1,721 of them: more "
                     "than 28 min, filled under 5 min). measure_holes lists their sizes; simplify_layout with "
                     "fill_ground_holes fills them.")

    stacked, note = _stacked_edges(merged, layers, unit_um)
    if note:
        notes.append(note)
    elif stacked["edges"]:
        oblique = (f", {stacked['not_axis_parallel']} of them not axis-parallel (e.g. 45 degrees)"
                   if stacked["not_axis_parallel"] else "")
        hints.append(f"{stacked['edges']} conductor edges lie on one line with edges of other layers{oblique}. A "
                     "coarse mesh can leave zero-volume elements in the dielectric between such edges (gds2palace "
                     "issue 131). gds2palace 0.13.3 and newer refines Elmer thermal models there by default "
                     "(settings['stacked_edge_refinement']); for other models these edges are the first suspect if "
                     "meshing fails with zero-volume or flat elements.")
    return openings, stacked, hints, notes


def check_layout_complexity(gds_file, stackup_file, cellname="", purposelist=(0,), variable_overrides=None,
                            geometry=True):
    from gds_simplify_for_em import estimate_polygon_count, estimate_polygon_count_by_layer

    gds_file = os.path.abspath(gds_file)
    start = time.perf_counter()
    stackup_path, roles = _stackup_layer_roles(stackup_file, variable_overrides)
    counts = estimate_polygon_count_by_layer(gds_file, cellname, list(purposelist) or None)
    cell, tops, (x0, y0, x1, y1) = _cell_summary(gds_file, cellname)

    lo, hi = PORT_LAYER_RANGE
    # a stackup layer with a Datatype is counted on that datatype; its layer number's count from purposelist
    # is not what the model reads
    pairs = [k for k in roles if isinstance(k, tuple)]
    pair_numbers = {k[0] for k in pairs}
    read = {layer: n for layer, n in counts.items() if layer in roles}
    for number, datatype in pairs:
        n = estimate_polygon_count(gds_file, cellname, [(number, datatype)], None)
        if n:
            read[(number, datatype)] = n
    known = set(roles) | pair_numbers
    ports = {layer: n for layer, n in counts.items() if layer not in known and lo <= layer <= hi}
    ignored = {layer: n for layer, n in counts.items() if layer not in roles and not lo <= layer <= hi}
    total = sum(read.values())
    width, height = x1 - x0, y1 - y0
    area_mm2 = width * height * 1e-6

    layers = []
    hints = []
    for layer, n in sorted(read.items(), key=lambda item: -item[1]):
        share = n / total if total else 0.0
        role = roles[layer]
        if isinstance(layer, tuple):        # with a Datatype in the stackup: "68/20" in the texts below
            layers.append({"layer": layer[0], "datatype": layer[1], "polygons": n, "share": round(share, 3),
                           "stackup_role": role})
            layer = f"{layer[0]}/{layer[1]}"
        else:
            layers.append({"layer": layer, "polygons": n, "share": round(share, 3), "stackup_role": role})
        if share >= HINT_SHARE and n >= HINT_MIN_POLYGONS:
            if any(r.startswith("via ") for r in role):
                hints.append(f"Layer {layer} ({', '.join(role)}) has {share:.0%} of the polygons: probably via arrays. "
                             "simplify_layout with merge_vias, or merge_polygon_size in the model script, reduces them.")
            elif any(r.startswith(("conductor ", "sheet ")) for r in role):
                hints.append(f"Layer {layer} ({', '.join(role)}) has {share:.0%} of the polygons: if this is dummy "
                             "fill, simplify_layout with remove_floating_fill removes the unconnected pieces.")

    openings = stacked = None
    geometry_notes = []
    if geometry:
        openings, stacked, geometry_hints, geometry_notes = _geometry_checks(gds_file, stackup_file, cellname,
                                                                             purposelist, variable_overrides)
        hints += geometry_hints

    return {
        "gds_file": gds_file, "cell": cell, "top_level_cells": tops, "stackup_file": stackup_path,
        "size": {"width": round(width, 3), "height": round(height, 3), "area_mm2": round(area_mm2, 4),
                 "unit": "GDSII user unit (microns for IHP layouts)"},
        "polygons_read_by_gds2palace": total,
        "polygons_per_mm2": round(total / area_mm2, 1) if area_mm2 > 0 else None,
        "port_layer_polygons": dict(sorted(ports.items())),
        "ignored_layer_polygons": sum(ignored.values()),
        "layers": layers,
        "openings": openings,
        "stacked_edges": stacked,
        "hints": hints,
        "seconds": round(time.perf_counter() - start, 2),
        "notes": [
            "Polygon counts come from the cell hierarchy without flattening (arrays counted as columns x rows), "
            f"datatypes {list(purposelist)}; only layers of the stackup count as read by gds2palace.",
            "This is a report, not a pass/fail check: there is no measured polygon limit for FEM. Mesh size and "
            "run time depend on the smallest features and the mesh settings too; generate_model gives the "
            "actual mesh size. (setupEM warns above 50,000 polygons, but only because its layout preview "
            "gets slow.)",
        ] + ([
            "openings: openings per merged metal layer, from measure_holes (repeated: >= 20 of one size in a "
            "ground plane; other: the rest in ground planes).",
            "stacked_edges: edges of the merged conductor and sheet layers (not vias) that lie on one line, within "
            f"{STACKED_EDGE_TOLERANCE_UM * 1000:g} nm, with edges of other layers at other heights: gds2palace's "
            "rule for its thermal mesh refinement (it also counts via edges); examples (not axis-parallel) in um.",
        ] if geometry else []) + geometry_notes,
    }


def simplify_layout(gds_file, stackup_file, output_file="", cellname="", remove_floating_fill=False,
                    fill_cutouts=False, merge_vias=False, via_merge_size=1.0, merge_per_layer=False,
                    fill_minsize=1.0, fill_maxsize=None, fill_mincount=20, max_hole_area=None,
                    exclude_layers=None, variable_overrides=None, fill_ground_holes=False,
                    ground_hole_mincount=20, merge_contacts=False):
    from gds_simplify_for_em import estimate_polygon_count_by_layer, layers_from_stackup, run_simplify

    if not (remove_floating_fill or fill_cutouts or merge_vias or merge_per_layer or fill_ground_holes):
        raise ValueError("Choose at least one operation: remove_floating_fill, fill_ground_holes, merge_vias, "
                         "merge_per_layer (or fill_cutouts with an explicit max_hole_area).")
    if fill_cutouts and max_hole_area is None:
        raise ValueError("fill_cutouts needs an explicit max_hole_area (total hole area per polygon, um2) "
                         "from the user. For repeated openings in ground planes, measured in the layout, use "
                         "fill_ground_holes (see measure_holes).")
    if merge_vias and not via_merge_size > 0:
        raise ValueError("via_merge_size must be > 0.")

    gds_file = os.path.abspath(gds_file)
    if not os.path.isfile(gds_file):
        raise FileNotFoundError(gds_file)
    if not output_file:
        base, ext = os.path.splitext(gds_file)
        output_file = f"{base}_simplified{ext or '.gds'}"
    output_file = os.path.abspath(output_file)
    if os.path.normcase(output_file) == os.path.normcase(gds_file):
        raise ValueError("output_file must differ from gds_file: the original layout is never overwritten.")

    hole_note = None
    if fill_ground_holes:
        from .holes import measure_holes
        holes = measure_holes(gds_file, stackup_file, cellname, ground_hole_mincount, variable_overrides)
        hole_note = "fill_ground_holes: " + holes["suggestion"]["reason"]

    _, _, _, metals_list = read_stackup(stackup_file, variable_overrides)
    excluded = {int(n) for n in exclude_layers or []}
    metal_layers, via_layers = layers_from_stackup(metals_list, PORT_LAYER_RANGE)

    def number(spec):       # an entry is a layer number, or (layer, datatype) for a stackup layer with a Datatype
        return spec[0] if isinstance(spec, tuple) else spec
    metal_layers = [n for n in metal_layers if number(n) not in excluded]
    via_layers = [v for v in via_layers if number(v[0]) not in excluded]
    contacts_kept = []
    if merge_vias and not merge_contacts:
        from .common import gds_layer
        contacts = {}
        for m in metals_list.metals:
            if m.is_via and (m.name or "").upper() in CONTACT_NAMES:
                n, datatype = gds_layer(m.layernum)
                contacts[n if datatype is None else (n, datatype)] = m.name
        contacts_kept = [(contacts[v[0]], v[0]) for v in via_layers if v[0] in contacts]
        via_layers = [v for v in via_layers if v[0] not in contacts]

    before = estimate_polygon_count_by_layer(gds_file, cellname, [0])
    design_name = _cell_summary(gds_file, cellname)[0]
    start = time.perf_counter()
    with captured_output() as log:
        run_simplify(gds_file, metal_layers, output_file, cellname=cellname,
                     do_cutouts=fill_cutouts, max_hole_area=max_hole_area,
                     do_floating=remove_floating_fill, fill_minsize=fill_minsize, fill_maxsize=fill_maxsize,
                     fill_mincount=fill_mincount, do_merge=merge_per_layer,
                     via_layers=via_layers if merge_vias else None, via_merge_size=via_merge_size if merge_vias else 0,
                     fill_ground_holes=fill_ground_holes, ground_hole_mincount=ground_hole_mincount)
    seconds = time.perf_counter() - start

    # the output can have several top-level cells (subcells left over after flattening), and merging
    # renames the design cell to <name>_merged_by_layer...: find the design by its name, else by area
    from gds_simplify_for_em import open_gds_cell
    library, _ = open_gds_cell(output_file, "")
    tops = library.top_level()

    def area(c):
        box = c.bounding_box()
        return 0 if box is None else (box[1][0] - box[0][0]) * (box[1][1] - box[0][1])

    main = ({c.name: c for c in library.cells}.get(design_name)
            or next((c for c in sorted(tops, key=lambda c: len(c.name)) if c.name.startswith(design_name)), None)
            or max(tops, key=lambda c: (area(c), c.name)))
    after = estimate_polygon_count_by_layer(output_file, main.name, [0])

    layers = []
    for layer in sorted(set(before) | set(after)):
        if before.get(layer, 0) != after.get(layer, 0):
            layers.append({"layer": layer, "before": before.get(layer, 0), "after": after.get(layer, 0)})
    log_lines = [line for line in log.getvalue().splitlines() if line.strip()]
    result = {
        "output_file": output_file, "cell": main.name, "top_level_cells": [c.name for c in tops],
        "polygons_before": sum(before.values()), "polygons_after": sum(after.values()),
        "changed_layers": layers, "seconds": round(seconds, 1),
        "metal_layers_processed": metal_layers,
        "via_layers_merged": [v[0] for v in via_layers] if merge_vias else [],
        "log_summary": [line for line in log_lines if not line.lstrip().startswith(("repairing", "replacing"))
                        and " : repairing " not in line and " replacing " not in line][-30:],
        "notes": ["The original file is unchanged. Use output_file in the model script (gds_filename)."],
    }
    if hole_note:
        result["notes"].append(hole_note)
    contacts_kept = [(name, spec) for name, spec in contacts_kept if before.get(number(spec), 0)]
    if contacts_kept:
        kept = ", ".join(f"{name} ({spec if not isinstance(spec, tuple) else f'{spec[0]}/{spec[1]}'})"
                         for name, spec in contacts_kept)
        result["notes"].append(f"Contacts not merged: {kept}. They sit on Activ, and in a thermal model merging "
                               "them changes the heat path at the device. merge_contacts=True merges them too.")
    if merge_vias:
        result["notes"].append("Merged vias keep their fill factor (a GDS property per merged via): gds2palace "
                               "0.13.3 and newer uses it for fill_factor_correction.")
    if len(tops) > 1:
        result["notes"].append(f"The output has {len(tops)} top-level cells. gds2palace reads the first top-level "
                               f"cell unless cellname is set: set cellname = '{main.name}' in the model script.")
    return result
