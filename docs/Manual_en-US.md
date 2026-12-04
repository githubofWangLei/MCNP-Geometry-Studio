# MCNP Geometry Studio v0.56 User Manual

Windows · English edition

## 1. Get started

MCNP Geometry Studio opens MCNP input decks, reconstructs their constructive solid geometry (CSG) for inspection, and lets you edit material assignments, check geometry and export CAD, meshes and images. It runs independently of MCNP. The scope of its checks is the supported geometry and material definitions. Source definitions, tally cards and nuclear data still need to be checked for the intended transport calculation.

1. Extract the entire Windows ZIP and keep the `runtime` directory beside `MCNPGeometryStudio_v56_EN.exe`. Double-click the executable. The package includes its runtime dependencies.
2. Choose **About → Software Information** and confirm that the version is **0.56**.
3. Choose **File → Load Example** to open the built-in example. The same deck is included in this manual bundle as `examples/demo.i`.
4. Wait for the geometry to appear. The **MCNP Geometry** tree groups cells by material. Expand a group, click a cell and read **Cell Information** below the viewport.

The example contains a steel box with a through hole (cell 1), vacuum in the hole around the insert (cell 2), a spherical insert (cell 3), and a separate aluminum cylinder (cell 4). Cell 99 is the exterior region. It is listed but normally skipped during the first mesh build.

| Quantity | Unit |
| --- | --- |
| Input, sampling, ruler, translation, clip and section coordinates | cm |
| Rotation | Degrees |
| Cell volume | cm³ |
| Geometry from **File → Export** | mm |
| Mesh from **Geometry → Export Selection to STL/VTP** | cm |

## 2. Navigate the workbench

The center displays the active CAD view. Use the camera at the upper left to export an image. The orientation cube and the full-screen toggle sit at the upper right of the 3D view. The selection buttons and CAD toolbar are below the view. The three lower tabs are **Cell Information**, **Material Information** and **Parse and Rebuild Report**. The right-hand **Input File** pane holds the original and working text.

![Figure 1. ① Menu bar, ② cell tree, ③ CAD view, ④ material list, ⑤ information and report tabs, ⑥ Input File toggle.](images/en-US/workspace.png)

1. Click the triangle on a left-hand panel heading to expand or collapse the panel. Use **MCNP Geometry** for the cell tree, **Input Material Library** for the material list, **Sampling Bounds and Resolution** for reconstruction settings, and **Visibility and Cell Selection** for rendering and display transforms.
2. Drag a splitter between adjoining sections to give the geometry view, report, cell tree or material list more room.
3. Click **Input File** at the far right of the CAD toolbar, or use **View → Input File**, to show or hide the input pane.
4. Use the lower tabs to switch between details. Clicking a cell opens **Cell Information**. Clicking a material in the library opens **Material Information**.

## 3. Open a model and choose what to load

1. Choose **File → Open Input**, then select a text deck. The filter includes `.i`, `.inp`, `.mcnp` and `.txt`. Use **All Files** for text inputs with other extensions.
2. In **Select Load Scope**, choose **Entire Input File** or **Specified Cells (single numbers or ranges)**.
3. For a partial build, enter source cell numbers such as `1, 3-4`. Separate individual numbers with a comma or space and use a hyphen for an inclusive range. Use positive IDs from the input file. A container with `FILL` includes its descendants, and a repeated source cell can match several assembly instances.
4. Under **Rebuild Workers**, choose **Automatic (workload and memory)** or **Fixed Worker Count**. For fixed mode, enter a number in the range shown by the dialog. Each worker uses its own memory.
5. Click **OK** and follow the progress dialog. To stop a build, click **Cancel Loading** and allow the task to finish cleaning up. The previous scene is retained when a build is canceled.

![Figure 2. ① Load scope, ② source cell numbers, ③ rebuild workers.](images/en-US/scope.png)

A partial build reads the full input and resolves dependencies, while limiting mesh construction to the requested cells. Other cells may still appear in the tree. Source cell counts refer to cards in the input. Assembly counts refer to placements after universe and lattice expansion. The two counts can differ.

## 4. Find, select, hide and reload cells

1. In **MCNP Geometry**, expand a material group. Use the search box to find a cell number, material ID, assembly path or status. Clear the search box to return to the full list.
2. Click a row or a visible surface to select a cell. Hold **Ctrl** to add or remove individual cells. In the tree, hold **Shift** to select a contiguous range.
3. Use a row's checkbox to change whether its mesh is visible. Use **Show Selected**, **Hide Selected**, **Show All**, **Hide All**, or **Isolate Selection** to change multiple rows. Hiding a selected cell keeps it selected so you can show it again. Use **Clear Highlight** or click empty space before starting a new selection.
4. Right-click a cell in the tree or 3D view for **Properties…**, **Go to Cell Card**, **Show Selected Cells**, **Hide Selected Cells**, **Locate Selected Cells** and **Change Material Colors**. Double-click a cell row to center and zoom the view on it.
5. To inspect filtered-out placements, enable **View → Show fully clipped repeated placements**. A fully clipped instance can appear in the list with an empty status.

![Figure 3. ① Edit cell properties, ② locate the source card in the input pane.](images/en-US/cell_context.png)

**Apply visibility by source cell number**

1. Choose **Geometry → Show Cells by Number…**.
2. Choose **Show Specified Cells**, **Show Only Specified Cells**, or **Hide Specified Cells**. Enter IDs and ranges in the same syntax as **Select Load Scope**, then click **OK**.
3. If a required cell has no mesh, select its row and click **Reload** in the left panel, or choose **Geometry → Reload Selected Cells**. Recheck the status and visibility checkbox after the build.

![Figure 4. ① Visibility operation, ② source cell numbers.](images/en-US/batch_visibility.png)

**Reload** rebuilds selected rows and generates missing meshes for checked cells. If neither set supplies a target, it rebuilds checked cells. It preserves checkbox states. To focus the rebuild on one row, clear unrelated selections and uncheck unrelated cells that still need meshes. Use **Rebuild Geometry** after editing cell boundaries, surface cards or the assembly structure.

## 5. Set sampling bounds and resolution

1. Expand **Sampling Bounds and Resolution**. Check the X, Y and Z minima and maxima in cm. Each maximum must exceed its minimum. Cover every structure you need to inspect.
2. Set **Reference Resolution / Uniform Sample Points**. The default is 150 and the range is 24–180. **Adaptive Subdivision (wall thickness and curvature)** is enabled by default. It refines locally where appropriate. The adaptive build can use several geometry reconstruction methods, so the reference setting does not specify a fixed voxel count for every cell.
3. Set **Load Workers** for the next build. Use automatic mode if project memory requirements are unknown.
4. Click **Rebuild with Current Settings** to apply the settings to the model, or **Reload** to rebuild and supplement the targeted cells.
5. Inspect critical passages, thin walls and curved boundaries in the 3D view and in sections. Check the report for cells affected by bounds, unsupported definitions or mesh failures.

![Figure 5. Sampling bounds, resolution, adaptive subdivision and worker controls.](images/en-US/sampling.png)

A model opens with inferred bounds when possible. Set a finite window manually when the report says automatic bounds are unresolved or when a region extends to infinity. Enlarging a window can increase the cost of reconstruction and make local features harder to resolve at a given reference setting. For detailed checks, use a window that covers the required region. The display ruler has its own bounds under **Grid Ruler**.

## 6. Inspect cell identity, shape and volume

1. Select a row or visible surface to open **Cell Information**. Enlarge the lower area if the details wrap.
2. Check **Cell ID**, **Assembly instance**, material, universe, hierarchy and assembly path. Each occurrence of a repeated source cell can have a different instance ID and position.
3. Read **Material density**, reconstruction time, bounding box, triangle count and display status. The position is the world-coordinate center of the bounding box, including any applied display transform. Cached timing describes the earlier reconstruction that populated the cache.
4. Wait for **Cell volume** to finish. Record the numeric value, the calculation method and whether it applies to the **full instance** or **within current sampling bounds**. In the sample, the full spherical cell 3 has radius 1.8 cm and a volume of approximately 24.43 cm³.

![Figure 6. Cell identity, volume method, geometric extent and rebuild details.](images/en-US/cell_info.png)

Volume is computed from the loaded CSG. For recognized shapes the program uses a geometric formula. More complex solids and clipped child placements can use CSG surface or interval integration, or a stratified sampling estimate. A sampling result can include geometric bounds. If the program cannot establish a reliable volume, read the method or status before using the number. Volume excludes display clipping and is independent of the displayed triangle count. A bounded result for an unbounded cell is valid only in the stated sampling window.

## 7. Inspect, edit and save input text

1. Select a cell and choose **Go to Cell Card** from its context menu. The right pane opens and highlights the source card and its continuation lines. With multiple cells selected, the current cell supplies the source ID.
2. Use **Original Input** to review the read-only snapshot and **Working Input (Editable)** to review the current text. A renumbered or deleted cell may still exist in the original snapshot even if it has no working-text match. Repeated placements point to the same source card.
3. Edit **Working Input (Editable)** directly. Under **Edit**, use **Undo Input Edit**, **Redo Input Edit**, **Cut**, **Copy** and **Paste** as needed.
4. After editing geometry text, click **Rebuild Geometry** and verify the report. The viewport and source-geometry checks use the most recently built model.
5. Choose **File → Save Input As** to write the working text. Use a new name to keep the original deck for comparison. If you need the reconstructed scene and its camera and colors, also save a geometry state file.

![Figure 7. The input pane locates a source card and its continuation lines.](images/en-US/input_location.png)

Material assignments, imports and applied void generation update the working text in the session. Use **Save Input As** when those edits should become a disk file.

## 8. Review, import and assign input materials

**Inspect a material and change its color**

1. In **Input Material Library**, click a material. The list shows **Material ID**, **Name / Details**, **Material Density** and **Cells**.
2. Read **Material Information** to check where the material came from, how many source cells and instances use it, and which densities occur. Scroll to view the original comments, the nuclide composition and associated cards.
3. Double-click a material row or a material group in **MCNP Geometry** to open its color picker. You can also select a cell or material and use **Edit → Change Material Colors**. Choose a color and confirm. Every cell with that material ID uses the new color.

![Figure 8. ① Material list, ② load materials, ③ clear list, ④ open the built-in library.](images/en-US/materials.png)

![Figure 9. Material Information showing density, nuclides and card text.](images/en-US/material_info.png)

MCNP cell density is separate from the M card's nuclide ratios. A negative cell density is mass density in g/cm³. A positive cell density is atomic number density in atoms/(barn·cm). In a material composition, the sign instead denotes mass or atomic proportions. One material ID can have several cell densities. A clearly labeled density comment such as `c density: 7.93 g/cm3` can supply a candidate when cell data are absent. Confirm the appropriate density when assigning a material.

**Import cards from another deck**

1. With a model open, click **Load Materials** and select a full MCNP deck or material-card text containing M cards and any associated MT/MX cards.
2. Review the material list and **Parse and Rebuild Report**. An unused ID can be preserved. A conflicting ID is reassigned and the associated cards follow the new ID. Use the mapping in the report to identify the import.
3. Right-click a material and choose **Remove Material M… from List**, or use **Clear Material List**, to manage the list. This changes the list display. The input definitions and existing assignments remain in the model. To change a cell assignment, use its **Properties…**.

![Figure 10. Material list actions for removing an entry from the list or saving a recipe.](images/en-US/material_context.png)

**Assign material and density to cells**

1. Select a cell or a group of cells. Open **Properties…** from the context menu, or choose **Edit → Cell Properties…**. Review the listed source cell IDs and the number of affected instances before applying.
2. Select a **Material** already present in the input material library. Choose **M0 · Vacuum** to assign vacuum. Its density field may be left blank.
3. For other materials, choose a value from **Detected Densities** or enter a positive value under **Material Density (Editable)**. Set **Density Unit** to **Mass density · g/cm³** or **Atomic number density · atoms/(barn·cm)**. If there are several candidates, check each target instead of assuming that the prefilled candidate suits the entire selection.
4. Click **Apply**. Confirm the new material groups, colors and cell cards. The change appears in the working text and in all occurrences of each edited source cell. Geometry meshes, display transforms and camera remain available.
5. Check dependent `LIKE/BUT` cells if the model uses them. An inheriting cell follows material and density changes that apply to its inherited fields. Use the input editor for definitions the properties dialog flags as unsupported, then rebuild and verify the result.

![Figure 11. Cell Properties with the material selector, density candidates and units.](images/en-US/properties.png)

## 9. Use built-in recipes, custom materials and cross-section indexes

**Add a built-in recipe to the current deck**

1. With a deck open, click **Built-in Material Library…** below the input materials.
2. Select a **Built-in Recipe**. The library includes water, generic stainless steel, ICRU skeletal muscle, polyethylene, pure aluminum and a sample aluminum alloy.
3. Review **Material Name in Input**, **Mass Density (g/cm³)** and **Element Mass Fractions (Editable)**. Use a verified composition and density when representing a particular grade or application.
4. For geometry work without a library suffix, leave **Cross Sections Unspecified (Geometry Only)** selected. Click **Add to Input Materials**. The program allocates an available M number and adds the card text and recipe comments to the working input. Assign it to cells using **Properties…**.

![Figure 12. The built-in material recipe, composition and cross-section controls.](images/en-US/builtin.png)

**Create a custom recipe**

1. Choose **Built-in Material Library… → New Custom Material…**. Enter a **Material Name**. Under **Density (Optional)**, supply a positive density and select its unit if known.
2. In **MCNP Material Cards and Comments**, enter exactly one M card. The entry can include comments, continuation lines and MT/MX cards with the same material ID.
3. Click **Save to Material Library**. The recipe is saved in the local user profile.
4. Select the new **Custom ·** recipe from the built-in library's drop-down list and click **Add to Input Materials**. The saved nuclides, fractions and table suffixes are reused.
5. To reuse a current input material, right-click its library row and choose **Save to Material Library…**. To keep a copy of the recipe shown in the built-in dialog, use **Save Current Recipe to Library**. The save dialog lets you review the name, density and card before committing the custom entry.

![Figure 13. Enter the name, optional density and MCNP cards of a custom material.](images/en-US/custom.png)

**Register an index and use an ACE suffix**

1. With a built-in recipe selected, click **Register Cross-Section Library (xsdir or OpenMC XML)…** and select the index file you use locally.
2. Set **Library Name** and **Version** from the index documentation. Choose the registered index under **Cross-Section Library and Version**.
3. For an MCNP `xsdir`, select the **ACE Table Suffix** present in the index. When adding the material, review any diagnostic about missing tables or inaccessible ACE files.
4. An OpenMC XML index provides a nuclide coverage reference. MCNP transport requires a usable ACE index and tables. Check thermal scattering data separately when applicable. Custom materials retain their saved suffixes.

## 10. Set the 3D view, ruler and display transforms

**Move the camera**

1. In the viewport, drag with the left mouse button to rotate, drag with the middle button to pan, and scroll to zoom.
2. On the CAD toolbar, click **Fit to Window** to frame the visible geometry or **Isometric** for the default oblique angle. Click **XY**, **XZ** or **YZ** for a standard view. Equivalent commands are available from **View**.
3. On the orientation cube at upper right, click a face for a standard view, an edge or corner for an oblique view, or **ISO** for the isometric view.
4. Double-click a cell in the tree, or use **Locate and Highlight**, to focus on a small target. If a large model displays a lightweight overview, isolate the target to inspect its full mesh.

![Figure 14. ① Grid ruler, ② origin axes, ③ 3D clip, ④ 2D section, ⑤ input pane toggle.](images/en-US/view_tools.png)

**Set the coordinate guides**

1. Click **Grid Ruler** to toggle the ruler. Click its drop-down arrow and choose **Scale Bounds…**, or use **View → Scale Bounds…**.
2. Select **Fit to visible geometry automatically** or **Set bounds manually (cm)**. For a manual ruler, enter X, Y and Z limits. **Use Current Geometry Bounds** fills the fields with the current extent as a starting point.
3. Click **Apply** to preview or **OK** to apply and close. Use **Restore Automatic Bounds** from the ruler menu to return to automatic mode. These settings only control annotation and framing.
4. Click **Axes** to show the axes at the world origin. With a model far from (0, 0, 0), fitting the origin and model into the same frame can make the model look small. Toggle **Axes** off and refit if you want to focus on the model.

![Figure 15. Set automatic or manual ruler bounds in world coordinates.](images/en-US/ruler.png)

**Adjust opacity, wireframe and position**

1. Expand **Visibility and Cell Selection**. Change **Global Opacity** to see through outer parts or enable **Wireframe** to view mesh edges. Restore an opaque surface view for color and shape comparisons.
2. Select the cell to move. Enter translation in **Translate (cm)** and angular increments in **Rotate (°)**, then click **Apply Increment to Selection**. Repeated applications accumulate. **Geometry → Apply Current Translation and Rotation** uses the same values.
3. Use **Restore Original Geometry for Selection** to clear that cell's display transform. For later review, save a state file.

![Figure 16. Rendering controls and translation and rotation fields.](images/en-US/transform.png)

Display transforms are for inspection and export. Edit the corresponding input cards and rebuild if the movement belongs in the MCNP model.

## 11. Clip the 3D view and make a 2D section

**Cut a 3D preview**

1. Show the cells you want to inspect and click **3D Clip** on the CAD toolbar, or choose **View → 3D Clip**. The clipping controls move into the viewport area. When starting with visible geometry and no active clip, the tool enables Y.
2. Enable one or more axes. Drag a slider or enter a world coordinate in cm. For each axis, use **Reverse** to keep the side at or below its plane coordinate. With **Reverse** clear, the opposite side is kept.
3. Use **Show Reference Planes** to see the plane locations. During slider movement the program shows a preview. After release it calculates cut faces from the meshes and colors the closed cuts by material. Open surfaces retain their boundaries.
4. Use **Clear Clip** to clear the planes. Click **End 3D Clip** or toggle **3D Clip** off to return the controls to the sidebar and restore the uncut view. The **Geometry → 3D Clip** submenu also exposes the axis toggles.

![Figure 17. ① Enable Y, ② enter its world coordinate, ③ reverse the retained side, ④ click 3D Clip again to exit.](images/en-US/clip.png)

**Plot a 2D section in the CAD area**

1. Click **2D Section**, or choose **Geometry → Show 2D Section…**. The CAD area changes from the 3D model to the section.
2. Select the normal X, Y or Z and enter its world coordinate in cm. Click **Update Section**. For example, Z = 0 in the uncut demo gives an XY view through the box, hole, insert and cylinder.
3. Read the output axes and number of cell sections. Scroll to zoom, drag with the left mouse button to pan, or click **Fit Section**. Open contours can appear as outlines.
4. After changing visibility, section settings or clipping, click **Update Section** to recalculate. Click **Return to 3D** to return to your camera view.

![Figure 18. ① Section axis, ② world coordinate, ③ update the section, ④ return to 3D.](images/en-US/section.png)

This section uses the visible rebuilt meshes, including display transforms and active 3D clipping. For source-cell membership with hidden cells included, use **Original CSG Validation**.

## 12. Use full screen and save an image

1. Click the expand icon at the upper right of the CAD area, choose **View → Fullscreen Geometry**, or press **F11**. Full screen works with either the 3D view or 2D section. The camera and return control are available there.
2. To return, click the collapse icon in the same corner, press **Esc**, or press **F11** again.
3. Arrange the 3D camera or 2D section as needed. Click the camera icon at the **upper left** of the CAD view or choose **View → Save Image…**.
4. In **Export CAD Image**, choose **Image Format** and a **Resolution Scale** from 1× to 4×. Read the **Output Size** before saving. PNG and TIFF support **Transparent Background**. JPEG uses the view background.
5. Click **Choose Save Location…**, give the file a name with the chosen extension, and save. View the result to confirm the framing. If the size exceeds 8,192 pixels on one side or 33.55 million pixels overall, lower the scale.

![Figure 19. ① Camera at upper left, ② full-screen return control at upper right.](images/en-US/fullscreen.png)

![Figure 20. ① Format, ② resolution scale, ③ transparent background, ④ choose the save location.](images/en-US/image_options.png)

A 3D image renders the current camera, displayed cells, material colors, clip and enabled guides. A 2D image keeps the section's current framing, pan and zoom. This command renders the CAD view for illustration. Use the state and input saving commands to preserve underlying data.

## 13. Check the original CSG geometry

The commands under **Geometry → Original CSG Validation** use the loaded input geometry and assembly. They include hidden cells and use original input coordinates in cm before display transforms or clipping. Rebuild first if your working geometry text has changed.

**Point Query…**

1. Open **Point Query…**, enter X, Y and Z and click **OK**.
2. Read the matched instance IDs, source cells, material IDs, assembly paths and any errors in **Parse and Rebuild Report**.
3. In the demo, query (0, 0, 0) to find the spherical insert, cell 3 / M2. For a point close to a boundary, sample slightly to either side and compare the results.

![Figure 21. Enter XYZ coordinates for a source-geometry point query.](images/en-US/query_point.png)

**Ray Traversal and Wall Thickness…**

1. Open **Ray Traversal and Wall Thickness…** and enter distinct start and end coordinates. For the demonstration deck, try (−10, 0, 0) to (15, 0, 0).
2. Click **OK**. Read the ordered `segments` in the report, with `start_cm`, `end_cm`, `length_cm`, source cells and materials. The length is measured along this finite line, so it represents normal wall thickness only if the ray crosses the wall in the normal direction.
3. Check `complete` and `errors` before drawing conclusions. The intersection calculation uses numerical roots. A tangent contact has no segment of positive length.

![Figure 22. Enter the endpoints of the line through the model.](images/en-US/query_ray.png)

**Sample for Overlaps and Unassigned Space…**

1. Review the last built sampling bounds. Select **Sample for Overlaps and Unassigned Space…** to run a fixed-seed, 10,000-point spot check inside that window.
2. Read the overlap and unassigned counts, example coordinates and errors in the report. Use **Point Query…** or a section to investigate examples. An unassigned sample can be outside the intended model domain. A clean sample leaves open the possibility of gaps or overlaps between sample points.

**Original CSG Section…**

1. Open **Original CSG Section…**, select the **Section Normal** and confirm. Enter the plane coordinate in cm and confirm again.
2. Read the separate plot. It samples the original CSG at the centers of a 256 × 256 pixel grid over the last built bounds. Red marks multiple cell memberships. The background marks unassigned points. Thin features can fall between pixels.
3. Click **Save Section as PNG** to save the plot. To save the CAD viewport's mesh-based section, use the camera in **2D Section**.

![Figure 23. The original CSG section and its PNG export command.](images/en-US/query_section.png)

## 14. Generate void cells

1. Choose **Geometry → Generate Void Cells…**. Confirm that the right-hand working text contains the model to be filled.
2. Enter finite minima and maxima on each axis in cm, then click **OK** to calculate.
3. In **Void Generation Results**, review the proposed cell IDs and universes. Click **Close Without Applying** to keep the working text as it is, or **Apply to Working Input and Rebuild** to insert the definitions.
4. Check the new M0 cells, the report and an original CSG section. Save the working deck with **File → Save Input As** once verified.

![Figure 24. Set finite bounds for void generation.](images/en-US/void.png)

The root-universe complement is bounded by the specified box. Child-universe gaps are handled under their parent container constraints. The calculation excludes existing voids, material cells and containers, including hidden cells. An existing exterior complement can already occupy the proposed gap. Correct parsing errors before using the operation. To regenerate a previous automatic fill, undo that edit or reopen the earlier input first.

## 15. Export surface meshes and analytic CAD solids

All geometry exports under **File → Export** convert cm to mm. Set or check the receiving application's length unit, especially for STL.

![Figure 25. Mesh, project and analytic STEP commands in File → Export.](images/en-US/export_menu.png)

| File → Export command | Representation and retained data |
| --- | --- |
| **STEP Faceted Geometry…** | Faceted STEP bodies and shells from the rebuilt triangles. Curved shapes are tessellated. |
| **STL Triangle Mesh…** | Binary surface triangles. Use mm on import. STL offers no standard material assignments or colors. |
| **MonteCarloStudio Project (.mcsp)…** | Surface preview project with geometry, colors and MCNP source and cell metadata. It carries no transport tetrahedra. |
| **VTK Geometry and Materials…**, **VTP Geometry and Materials…** | Surface meshes with source and instance IDs, material ID, RGB and metadata for visualization and further checks. |
| **PLY Colored Geometry…** | Surface mesh with vertex colors. |
| **Analytic CAD Solids to STEP…** | Closed solids constructed from the original CSG, with source and material information and a validation report. |

**Export rebuilt surfaces or a MonteCarloStudio preview**

1. Choose the mesh or project format. In **Export Scope**, choose **Visible Cells**, **All Rebuilt Cells (Including Hidden)**, or **Selected Cells**. Cells without generated meshes are outside the mesh export.
2. Keep **Apply Current 3D Clip** selected to use the active planes. Clear it for uncut surfaces. Display translations and rotations are applied in either case. Cut faces travel with closed meshes. Open surfaces retain their boundary edges.
3. Check the cell and triangle counts and the estimated file size. Click **OK**, select a path, and wait for completion.
4. Read the final counts and any skipped-face or skipped-cell message. Import the result and verify the extent and units. Use **Cancel Export** if necessary and let cancellation finish.

![Figure 26. Scope, clipping and file size estimate for a mesh export.](images/en-US/mesh_export.png)

The legacy **Geometry → Export Selection to STL/VTP** command writes the current selected display mesh in **cm**. Use **File → Export** when exchanging geometry in mm.

**Export analytic solids**

1. Choose **File → Export → Analytic CAD Solids to STEP…**.
2. Select **Visible Cells**, **Selected Cells**, or **All Parsed Instances (including cells without display meshes)**. The last option skips exterior instances by design. It can include instances that have no preview mesh.
3. Leave **Apply Current Translation, Rotation, and 3D Clip** checked to include these display settings. Clear it to export the original input positions without the display planes. Unbounded geometry is trimmed to the built sampling bounds.
4. Click **OK** and save as `.step` or `.stp`. The exporter checks solid topology, spatial membership and STEP readback.
5. Open the accompanying `.report.json` and check the object count, geometry checks, skipped or empty entries, density metadata and readback. For a failed export, review the displayed error and `.failed.report.json` if one was written. In the destination CAD program, check units, dimensions, material names, colors and a few critical sections.

![Figure 27. Analytic STEP scope and the display-transform and clip option.](images/en-US/step_export.png)

Analytic STEP retains source cell and instance identity, material tags, density information and colors. Receiving applications can expose this metadata differently. Keep the validation report and source deck when material assignments or dimensions must be traceable.

## 16. Save and reopen a model or a view project

1. For an edited MCNP deck, choose **File → Save Input As**. This saves the working text on disk.
2. To resume the same geometric inspection, choose **File → Save State File…** or press **Ctrl+S**. Save a `.mgstate` after the geometry has been built. It includes the input snapshot, working input, generated meshes, materials and colors, visibility, transforms, camera, 3D clipping, guides and view mode.
3. Choose **File → Open State File…** or press **Ctrl+O**, then select the saved file. You can also drop the state file on the EXE icon to open it at startup. The program restores the saved meshes directly. After restoring a partial build, use **Reload** if you need missing meshes. If working edits were saved before a rebuild, update the built geometry when ready.
4. For older `.mgview` files, choose **View → Legacy View Project (no geometry) → Open View Project**. **Save View Project** is available in the same menu. This format stores the input and view settings, and reconstructs geometry on open. Rebuild pending geometry or resolution changes before saving a view project.

![Figure 28. File menu entries for input and geometry state files.](images/en-US/file_menu.png)

The Chinese and English editions use the same geometry state format. If an older state relies on original lattice placement data it does not contain, reopen the source deck or use the version that wrote the state. Verify a restored case by checking the saved scope, material assignments and view. **Ctrl+O** and **Ctrl+S** refer to state files in this workbench.

## 17. Read the report and resolve common problems

Open **Parse and Rebuild Report** below the viewport or choose **View → Parse and Rebuild Report**. Review parsing and hierarchy, bound inference, build or cache activity, skipped placements, material import mappings, queries and export messages. Select a cell to inspect its own reconstruction time. Several workers run concurrently, so per-cell durations do not add up to elapsed time.

![Figure 29. Parse and Rebuild Report in the lower information area.](images/en-US/report.png)

| Symptom or status | What to check |
| --- | --- |
| A cell is missing from the view | Clear search, expand the material group and check the row and status. Clear clipping, then use **Fit to Window** or **Locate and Highlight**. A checked cell with no mesh still needs **Reload**. |
| Automatic bounds are unresolved | Enter a finite window under **Sampling Bounds and Resolution**, then rebuild. Check the model's world coordinate range. |
| No intersection or fully clipped FILL placement | Inspect the CSG expression, the instance path and ancestor container bounds. A different placement of the same source cell can still contain geometry. Use **Show fully clipped repeated placements** if necessary. |
| Mesh missed or failed the closure check | Check the report, source surfaces, thin features and finite reconstruction window. Retry a targeted build with appropriate bounds. Use original CSG queries to help distinguish source geometry from a mesh problem. |
| A 2D section is blank or stale | Check the plane coordinate, row checkboxes and active 3D clips. Make sure the cells have meshes, then click **Update Section**. |
| Loading is slow or Windows reports insufficient memory | Find the latest stage in the report or runtime log. Use a partial build where practical, try automatic or fewer fixed workers, and check available memory and temporary storage. Save a state for models you inspect repeatedly. |
| Colors differ between cells or exports | Check material assignment, opacity, highlighting and the receiving application's color or material settings. |
| Exported dimensions differ by a factor of ten | Confirm whether the export came from **File → Export** in mm or the legacy selected-cell command in cm. |
| A material has no default density | Look for a cell card density or an explicit density comment with units. If none is present, enter a verified density in **Cell Properties…**. |
| Restored geometry differs from edited text | Review **Working Input (Editable)** and rebuild pending geometry changes. A state can contain both a previously built model and subsequent edits. |

The supported geometry includes common plane, sphere, cylinder, cone, quadric and torus forms, and macrobodies such as RPP, RCC, BOX, SPH, TRC, REC, ELL, WED, RHP/HEX and ARB. The parser handles intersections, unions and complements, universe fills and supported transformations, LIKE/BUT definitions, and implemented LAT=1 and LAT=2 lattice forms. Consult the report for the actual deck, especially for unfamiliar syntax or a partial build. The assembled preview is limited to a finite reconstruction. Use MCNP separately for particle transport.

## 18. Check the version, review logs and contact the author

1. Choose **Help → User Guide** for built-in shortcuts, or **About → Software Information** to check the active edition and version. **About → Acknowledgments** lists contributors.
2. Choose **Help → Runtime Logs…**. Select **Current Runtime Log** or an **Unexpected Exit** record in the drop-down. Click **Refresh** to reread it, **Open Log Directory** to view the files, or **Export Current Record…** to make a copy.
3. For a diagnostic bundle, choose **Help → Export Diagnostic Log…** or **About → Contact the Author → Export Diagnostic Log…**. Review the output before sharing. The diagnostic log includes session information and report text and can include local paths.
4. Open **About → Contact the Author** and use **Copy Email Address** to copy `1689480109@qq.com`. Include the version, Windows and display environment, exact operation, relevant IDs, whether it repeats, and the matching log. If appropriate to share, include a small reproducer or geometry state.

![Figure 30. Select, refresh or export a runtime log or crash record.](images/en-US/runtime_logs.png)

![Figure 31. Software Information identifies the active release.](images/en-US/about.png)

![Figure 32. Contact information and the diagnostic export command.](images/en-US/contact.png)

The English edition uses a separate local profile for settings, logs and custom materials. Use **Open Log Directory** to locate the active profile's log storage. Save custom material recipes by backing up `user_materials.json` from the profile. Cross-section registrations are in `cross_section_profiles.json`. Index files and ACE tables are managed separately.

## 19. Practice on the sample model

1. Choose **File → Load Example**. Expand **Material M0**, uncheck cell 2, then select cell 3 or double-click its row to focus the insert. Read its density and volume in **Cell Information**.
2. Open cell 4 **Properties…**. Review its current M3 density, then try a different available material and apply it. Use **Go to Cell Card** to compare **Original Input** and **Working Input (Editable)**. Reload the example to restore the sample inputs before the following checks.
3. Show the built example cells and set **3D Clip** to Y = 0. Try **Reverse**, then choose **Clear Clip**. Open **2D Section**, set Z = 0 and click **Update Section**. Save a PNG using the viewport's camera. Use **Point Query…** at (0, 0, 0) and compare the result with the section.
4. Choose **File → Export → STL Triangle Mesh…** or **VTP Geometry and Materials…** for the visible cells. Then export **Analytic CAD Solids to STEP…** and compare the file and report. Check the units in the destination software.
5. Save a state, reopen it and verify the view, materials, visibility and saved meshes.

| Shortcut | Action |
| --- | --- |
| **Ctrl+O**, **Ctrl+S** | Open and save a geometry state |
| **Ctrl+Z**, **Ctrl+Y** | Undo and redo working input edits |
| **Ctrl+H**, **Ctrl+Shift+H** | Hide and show the selection |
| **Ctrl+F** | Locate and highlight |
| **F11**, **Esc** | Toggle full screen and exit full screen |
