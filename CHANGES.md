# Changes

Weekly summary of changes to gds2palace_mcp, newest week first. Versions are
those of the package (`gds2palace_mcp.__version__`).

## Unreleased

- **`check_repeated_patterns` knows the vias that the model script merges.** It recommended preprocessing because of
  via fields, although most scripts merge them anyway (`merge_polygon_size`, 2 µm in setupEM's scripts). With the new
  argument `script_path`, it merges the vias as gds2palace does and counts the shapes that are left: on a 60 GHz power
  amplifier, 90 instead of 18,886, so nothing to simplify. Vias farther apart than the merge distance still count.
  Without the script, a note says how many of the repeated shapes are vias, and whether preprocessing would be
  recommended without them.
- **New names of bundled stackups.** gds2palace 0.17.0 ships its stackups for IHP's default chip height of 300 µm:
  new `SG13G2_FEM_300um.xml` and `SG13G2_FEM_300um_passi3D.xml` next to the 200 µm files, and `SG13CMOS5L_300um.xml`
  and `IntM4TM2_FEM_300um.xml` instead of `SG13CMOS5L_200um.xml` and `IntM4TM2_FEM_250um.xml`. `list_stackups` shows
  the ones you have installed. The tool descriptions and tests use the new names.

## 0.11.4 (released 2026-12-14)

- **Fixed: `check_layout_complexity` counts each straight edge once.** Merging a layer's shapes could leave extra
  corner points on a straight side, which then counted as several edges, and where they landed depended on the
  platform: the T582 test layout had 2 more stacked edges on Windows than on Linux. They are removed now, so the
  count is the same on every platform, and lower (14,886 instead of 17,032 stacked edges on that layout; the 45°
  ones unchanged).

## 0.11.3 (released 2026-12-07)

From issue #22 (whole-chip thermal model of a 60 GHz PA).

- **`check_layout_complexity` reports openings and stacked edges.** On the merged conductor layers it counts the
  openings in ground planes (as `measure_holes`), with a hint to `fill_ground_holes` when they repeat: on the PA's
  chip, 1,721 openings kept the OCC step running for more than 28 minutes. It also reports conductor edges that lie
  on one line with edges of other layers, by gds2palace's rule for its thermal mesh refinement (`stacked_edges`,
  with the 45° ones counted separately): in a coarse mesh they left zero-volume elements (gds2palace issue 131).
  The search sweeps each line instead of comparing every pair of edges on it, with the same result as gds2palace
  on three real layouts (0.07 s instead of 16 s on the T582 test layout). `geometry=False` gives the fast polygon
  count alone; above 100,000 conductor shapes the two checks are skipped.
- **Changed: `simplify_layout` leaves the front-end contacts unmerged.** `merge_vias` no longer merges the via
  layers named `Cont` and `EMITTER_CONTACT`: in a thermal model, merging an HBT's emitter contacts changes the
  heat path at the device. `merge_contacts=True` merges them as before. The result names the contacts that stayed,
  and says that merged vias keep their fill factor.

## 0.11.2 (released 2026-12-07)

- **Merged vias keep their fill factor.** Needs gds_prepare_for_EM 1.10.0 or newer. `simplify_layout` stores each
  merged via polygon's fill factor in the GDSII file, and gds2palace 0.13.3 and newer uses it for
  `fill_factor_correction`. Along 45° metal edges, merged vias follow the edge instead of ending in a staircase.

## 0.11.1 (released 2026-12-05)

- **Palace processes of every build.** A target's check and the run status count the Palace processes of the
  pip package palace-solver (`palace-real`) and of Palace on ARM, and their RAM, not only those of Palace's own
  x86 build (`palace-x86_64`).

## Week of 2026-11-30 (0.11.0, released 2026-11-30)

From the feedback in issue #13 (testing 0.8.0 in IIC-OSIC-TOOLS).

- **`suggest_mesh_size`: "accurate" is half the smallest gap from 2 µm down.** "Quick" stays one cell across
  the smallest width or gap, enough for design work; for final numbers, the D-band balun mesh convergence study
  needed half of it. A 2 µm gap now gives quick 2 µm, accurate 1 µm. `check_model_script` uses the same rule.
- **`check_model_script` notes FEM order 1 and the conductor model.** Order 1 is for checking ports and the
  setup, not for numbers. With `conductor_model` 'surface' (the default), a note says to use 'solve_inside' or
  'solve_inside_skin' when Q or loss matter. The server instructions also name order 3 as a cross-check, e.g. for
  MOM capacitors.
- **`passive_values` needs `connection` for 2-port files.** Peak Q and SRF depend a lot on it, so there is no
  default any more: the assistant asks how the device is connected in the circuit. 1-port files as before.
- **The agent guide comes from the installed gds2palace** (0.13.1 and newer include AGENTS.md), so it matches
  that version and works offline. With an older gds2palace, from GitHub as before.
- **Palace targets:** `list_targets(check=True)` reports the physical cores and threads, and `submit_simulation`
  warns when `-np` in `run_command` is above the physical cores (Open MPI stops with "not enough slots").
  Remote runs no longer fail in a container whose user has no passwd entry (`docker exec` with a bare UID).

## Week of 2026-11-23 (0.10.0, released 2026-11-29)

Still runs with gds2palace 0.12; the stackup format 3.2 additions below need gds2palace 0.13.0.

- **`inspect_stackup` shows the new stackup features of gds2palace 0.13.0:** limits of stackup variables
  (`variable_limits`), the `priority` of overlapping layers, thermal conductivity per direction
  (`thermal_conductivity_by_direction`), and the GDS datatype of a layer (`gds_datatype`).
- **Stackup layers with a Datatype in the layout tools:** `inspect_gds`, `check_ports`, `propose_ports`,
  `suggest_mesh_size`, `check_layout_complexity`, `check_repeated_patterns`, `measure_holes`, `simplify_layout` and
  the layout preview's colours now look at the datatype such a layer names (e.g. a line on 68/20), as the model
  does. Before, they looked at datatype 0 and reported these layers as empty or "not in stackup". `inspect_gds`
  also marks the other datatypes of such a layer number as not read. Not covered: `propose_ports` finds no pins
  or labels on these layers. Needs gds_prepare_for_EM 1.9.0.

## Week of 2026-11-16 (0.9.0 and 0.9.1)

### Tube ports in the port check (0.9.1)

- **`check_ports` knows tube ports.** gds2palace 0.12.0 builds a via port shape with area (short side more
  than 10 % of the long side) as the four side walls of its bounding box, one multielement port. The check
  now reports such a shape as a tube port and checks its outline against both layers, instead of one sheet
  along the shape's edge. Via ports drawn as lines are checked as before.
- Needs gds2palace 0.12.0 or newer.


### gdstk instead of gdspy; the design cell when no cell is named

- **Layouts are read with gdstk** instead of gdspy, like gds2palace 0.11, gds_prepare_for_EM 1.8 and
  gds_viewer 0.3, which this version needs. gdspy is no longer a dependency of the server; only
  gds_viewer's own command line still uses it. `add_ports` writes the layout with gdstk, without
  splitting large polygons.
- **Without `cellname`, every tool takes the design cell**, the top-level cell with the largest
  bounding box, never KLayout's `$$$CONTEXT_INFO$$$`: the same cell as gds2palace's `read_gds()`
  (`select_design_cell`). Before, the first top-level cell, which depends on the file's order.
- `simplify_layout` gets gds_prepare_for_EM 1.8: merged vias are complete (no strips cut out), and
  circuit blocks are no longer deleted as seal rings.

## Week of 2026-10-26 (0.6.0 to 0.8.0)

### Figures of merit for transformers, baluns, couplers and lines (0.8.0, issue #3)

- **New tool `figures_of_merit`:** values at chosen frequencies and min/max (with the worst case)
  in a band, optional plot. Port roles as in `passive_values`: defaults where the usual numbering is
  clear, required for couplers; the assistant asks the user if unclear.
- **Transformer:** L1, L2, k, Q1, Q2, minimum insertion loss (maximum available gain) and the source
  and load impedances of the simultaneous conjugate match, self-resonance of each winding.
- **Balun:** insertion loss (power that reaches neither output) and differential insertion loss
  (-|Sds21|), amplitude and phase imbalance, CMRR, input and differential output return loss.
- **Coupler / hybrid:** coupling, isolation, directivity, through loss, amplitude balance, phase
  difference. **Power divider:** split, balance, isolation, return losses.
- **Line** of known length: Z0, effective permittivity and loss in dB/mm from the ABCD matrix, with
  the phase unwrapped over frequency (warning when the file has too few points).
- **Differential** transformers and lines on 4 ports: `pairs`, evaluated on the differential 2-port.
- Checked on networks with known values (coupled inductors, ideal balun with set imbalance, branch-line
  hybrid, Wilkinson, lines over 1.3 wavelengths, differential versions built from mixed-mode data), and
  the optimum impedances against the transducer gain they give. On the D-band balun of the gds2palace
  study, amplitude and phase imbalance agree with S21/S31 computed directly.

### Mixed-mode S-parameters and network operations (0.7.0, issue #2)

- **New tool `transform_sparameters`:** writes a new Touchstone file (the input is never changed) and
  returns how its ports relate to the input's, so that `sparameter_summary`, `plot_sparameters`,
  `passive_values` and `fit_equivalent_circuit` work on the result.
- **`mixed_mode`:** differential and common-mode S-parameters for the given port pairs, e.g. `[[1, 3],
  [2, 4]]` for a differential line or `[[2, 3]]` for a balun with single-ended port 1. The result names
  each parameter in mixed-mode notation (file S21 → Sdd21 or Sds21), and gives transmission, reflection,
  mode conversion and the common-mode rejection (CMRR) per pair. Reference impedances: differential
  2 × z0, common mode z0 / 2.
- **`renormalize`** (one z0 or one per port), **`terminate`** (ports closed with ohm, open or short, the
  others renumbered) and **`cascade`** (two 2-ports; a second file on other frequency points is
  interpolated, one that doesn't cover the range is refused).
- Files with different reference impedances per port are written as Touchstone 2.0 (`[Reference]`).
- Checked on the D-band balun of the gds2palace mesh convergence study: power is conserved between the
  single-ended and mixed-mode forms to 1e-15, and the CMRR equals |S21 − S31| / |S21 + S31| computed
  directly.
- Needs scikit-rf 2.2.0: it fixes `innerconnect` (used to terminate and cascade), which in 2.1 kept the
  wrong S-parameter definition label for power-wave networks.

### Running Palace (issue #1)

- **Targets file:** the user lists where Palace may run in `~/.gds2palace_mcp/targets.toml`
  (`GDS2PALACE_MCP_TARGETS` for another path): simulation servers (ssh), and the local machine (WSL on Windows, or
  Linux). The tools only take a target name; hosts, folders and commands come from this file.
- **New tools:** `list_targets` (with `check`: reachable, run command found, RAM, Palace processes
  running there), `submit_simulation`, `simulation_status` and `fetch_results`.
- **Submit:** copies mesh, config and port information to the simulation server into a private folder of its own
  per run (`<remote_dir>/<user>/<project>/<model>_<job id>`, mode 700), starts the target's `run_palace`
  detached, and shows the log live in a terminal window. The RAM estimate is compared with the free RAM.
  A target refuses to start while Palace runs there (one run at a time, no queue).
- **Status:** running, finished, failed or stopped; port, frequency step and AMR iteration from
  the log, the run's own Palace processes and RAM (found by the job id in their environment, so other
  users' runs are never counted as ours), and others' runs as counts and user names only. Works after a
  restart: each run is recorded in `mcp_palace_job.json` in the model folder.
- **Fetch:** copies the results back (paraview field dumps only on request), makes the Touchstone files
  with gds2palace's `combine_extend_snp` on this computer, and returns the run summary. The run
  folder on the simulation server is deleted only with `delete_remote=True`.
- Tested on WSL (Palace 0.16) and on two Linux simulation servers over ssh (Palace 0.18): the fetched S-parameters
  of the same line model agree within 0.0013 dB.
- `docs/README.md`: new section "Running Palace"; "Where your data goes" and "What it can't do" updated.
- New dependency `tomli` on Python 3.10 (3.11 and newer read TOML themselves).

## Week of 2026-10-19 (0.1.0 to 0.5.0)

First week of the project: from a first read-only server to a tool set that
covers layout checks, port setup, mesh settings, model generation, and result
analysis.

### Model preparation

- **Server (0.1.0, 10-20):** stdio MCP server with `list_stackups`,
  `inspect_stackup`, `inspect_gds`, `check_model_script` and `generate_model`;
  resources for the AGENTS guide and the bundled stackups; prompt `new_model`.
  Needs gds2palace 0.9.1 or later.
- **Layout complexity (0.2.0, 10-21):** `check_layout_complexity` reports
  polygon count per stackup layer, layout size and density, and hints for
  simplification. `simplify_layout` runs setupEM's Simplify GDS pipeline
  (gds_prepare_for_EM 1.6) with the layers taken from the stackup.
- **Ground plane openings (0.4.0, 10-22):** `measure_holes` lists the repeated
  openings in ground planes; `simplify_layout(fill_ground_holes=True)` fills
  exactly those. `fill_cutouts` now needs an explicit `max_hole_area` from the
  user (the 1 um2 default is gone). Needs gds_prepare_for_EM 1.7.
- **Repeated patterns (0.5.0, 10-23):** `check_repeated_patterns` finds via
  fields, fill and tiles with holes from the cell hierarchy without flattening,
  names the `simplify_layout` option that reduces them, and recommends
  preprocessing from 1000 repeated polygons.
- **Ports (0.3.0, 10-22):** `check_ports` follows gds2palace's port geometry
  (also run by `check_model_script`); `propose_ports` suggests ports from IHP
  pins, labels or open trace ends; `add_ports` writes a layout copy with the
  port lines and returns the `add_port` lines. The proposals reproduce the real
  ports of the repo examples.
- **Mesh size (0.3.0, 10-22):** `suggest_mesh_size` proposes `refined_cellsize`
  from traces and coupled lines on the top two conductor layers. The 2 um / 5 um
  defaults apply to IHP stackups only; other technologies get a value from the
  smallest feature found, or a question to the user. `check_model_script`
  warns when the script's cell size is above the smallest feature.

### Model generation

- **Resource estimate (0.3.0, 10-22):** `generate_model` counts the mesh
  tetrahedra and estimates the Palace unknowns and the peak RAM per element
  order and coarse solve type, calibrated on runs in the gds2palace repo.
- **Long meshing runs (0.5.0, 10-23):** `generate_model` waits 5 minutes and
  then returns `still_running`; `wait_for_model` keeps waiting. The MCP server never
  stops a model generation. The meshing log goes to `<script>_generate.log` and
  is shown live in a terminal window, whose first line says that closing it does
  not stop the run.
- **show_in_gmsh (10-20):** opens the mesh, or the unmeshed geometry
  (`generate_model` `save_geometry`), in a detached gmsh window.

### Viewing and results

- **preview_layout (10-20 to 10-22):** layout PNG with labelled ports via
  gds_viewer. Without a stackup, or with an IHP stackup, it uses the SG13G2
  look with a semi-transparent fill under the patterns (`fill_alpha` 0.45; 0
  gives the exact KLayout look). With another stackup it takes the material
  colors from the stackup and adds a legend. `style` forces either look. Needs
  gds_viewer 0.2.0. `send_image=False` with `save_png` keeps the picture local.
- **S-parameters (10-20):** `sparameter_summary` (ports, range, passivity,
  reciprocity, values at frequencies), `plot_sparameters` (images),
  `show_sparameters` (plot_snp windows on the screen), `passive_values` (L or C,
  R, Q, peak Q, SRF with lumpedmodel's definitions).
- **summarize_results (0.3.0, 10-22):** Palace run summary through gds2palace's
  `palace_summary`: unknowns, mesh elements, run time, peak RAM, error
  indicator, AMR convergence with optional plot, Touchstone files, and
  "did NOT converge" counts. Needs gds2palace 0.9.2.
- **fit_equivalent_circuit (10-22):** runs `snp2le` (iic-jku) from the command
  line and returns the element values and the netlist. `snp2le` is called as a
  command, not a dependency (`pip install snp2le`).

### Fixes

- `simplify_layout` no longer fills holes of any size by default: on the Butler
  matrix it filled the 4 openings inside the coupler rings on TopMetal2 (+75,600
  um2 of metal) (10-21).
- `propose_ports` (0.4.1, 10-23): a label on a long trace near its end now marks
  that end instead of giving a port line across the middle; a label at a trace
  corner picks the longer of two equally close edges (2 of 8 Butler matrix ports
  got the chamfer edge before).

### Quality, platforms, packaging and docs

- **Tests (0.4.1, 10-23):** 112 pytest tests on generated layouts, stackups and
  Touchstone files with known answers, plus regression tests on the examples of
  the gds2palace, gds_prepare_for_EM and lumpedmodel repos (skipped without
  them), gmsh meshing and the stdio protocol. 9 deliberate changes to a scratch
  copy were all caught.
- **CI and platforms (0.5.0, 10-23):** GitHub Actions on Windows, Linux and
  macOS. Windows open through one helper with a display check; setup docs for
  Linux and macOS.
- **Versions (10-23):** the MCP server's instructions name the gds2palace_mcp and
  gds2palace versions, and `list_stackups` returns the versions of all packages
  the tools use, so the assistant can tell which MCP server it is talking to.
- **Docs and packaging (10-20, 10-21):** guide for RFIC designers new to MCP
  (`docs/README.md`), example inductor session (`docs/example_session.md`), data
  flow and deny rules for layout and mesh reads, README banner, PyPI project URLs
  with absolute links and images.
