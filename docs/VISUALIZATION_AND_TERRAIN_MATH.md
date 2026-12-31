---
document_id: visualization_and_terrain_math
title: Headless Visualization and Terrain Math
version: 0.1.0
status: draft
category: reference
last_updated: 2026-12-31
---

# Headless Visualization and Terrain Math

> **Status notice:** This document is a draft design reference for the planned platform. None of the pipelines, renderers, or analysis tools described here are implemented yet.

## 1. Purpose and Scope

This document records the clean-room headless visualization pipeline, mathematical formulas, analytical map definitions, occlusion calculation, and dual-output contract for the Minecraft 26.2+ Datapack Builder MCP platform.

It covers:

- Headless 2D and 3D rendering executed inside the Python domain engine from structured data supplied by the Fabric Dedicated Server Bridge.
- Mathematical definitions for terrain, elevation, contour, slope, curvature, and profile maps.
- Analytical rules for biome, lighting/mob-spawn, and surface material maps.
- Multi-view rendering, read-only cross-section clipping, and occlusion coverage calculation.
- The structured dual-output contract returned alongside generated images.

It does not cover:

- Blueprint (`MBP`) schema definitions or architectural CAD drawing symbols.
- Implementation details of the Fabric Dedicated Server Bridge protocol.
- Gameplay datapack testing (`mcfunction`, `predicate`, `loot_table`, `advancement`).

The platform MUST NOT require a Minecraft client to generate images, analyze terrain, inspect lighting, or verify structures.

## 2. Headless Rendering Pipeline

All visualizations MUST be generated in Python (`numpy` and `Pillow` for raster `PNG`, plus vector `SVG` generation) from structured voxel, terrain, light, and biome data provided by the Fabric Dedicated Server Bridge.

### 2.1 Branch 1: 2D Technical and Analytical Maps

Two-dimensional outputs serve both terrain intelligence and architectural drawings:

- Inputs are 2D `numpy` matrices (height, slope, curvature, biome ID, light level, surface material, or sliced block layers).
- Raster maps (`PNG`) apply colormaps or categorical palettes derived from mathematical transforms.
- Vector drawings (`SVG`) are used for sharp, labeled technical artifacts including floor plans, contours, elevations, and cross-sections.
- Technical and analytical outputs SHOULD include a grid overlay, legend or colorbar, compass orientation (`N` along `-Z`, `E` along `+X`), and coordinate ticks.

### 2.2 Branch 2: 3D Voxel Headless Renderer

Three-dimensional structure views (multi-view, isometric, free camera, and cross-section cuts) use either:

- A vectorized 3D voxel raycaster implementing the Amanatides–Woo 3D DDA traversal algorithm in `numpy`, or
- A face-culled software rasterizer that keeps only block faces adjacent to air or transparent blocks (culling occluded interior faces).

### 2.3 Non-Full Block Geometry Primitives

The 3D renderer MUST represent non-full blocks according to their authoritative `block_state` properties rather than drawing only unit cubes:

| Primitive | Block categories | State-driven geometry |
|---|---|---|
| `full_cube` | Solid opaque blocks | Unit `1 × 1 × 1` voxel |
| `stairs` | Stair blocks | Facing, half, and corner shape geometry |
| `slab` | Slab blocks | Bottom, top, or double slab |
| `wall` / `fence` / `pane` | Connectable vertical blocks | Directional connection arms/panes |
| `door` / `trapdoor` | Hinged openings | Facing, half, hinge, and open state |
| `fluid` | Water and other fluids | Translucent volume rendered with alpha blending |

### 2.4 Clean-Room Shading and Copyright Boundary

The repository MUST NOT contain Mojang source code, Minecraft server JAR files, or Mojang textures.

- By default, the renderer MUST use a clean-room internal material color palette.
- Directional face shading multiplies the base face color by face orientation:
  - Top face (`+Y`): `1.0`
  - East/West faces (`±X`): `0.8`
  - North/South faces (`±Z`): `0.65`
  - Bottom face (`-Y`): `0.45`
- Voxel ambient occlusion (AO) is computed at the 4 vertices of each visible face to emphasize corners, steps, and recesses.
- When authoritative server light data is present, face luminance MAY optionally be multiplied by the normalized light factor:

$$\text{light\_factor} = \frac{\max(\text{sky\_light},\ \text{block\_light})}{15}$$

- Local Minecraft client `.jar` textures, resource pack textures, and `biome_tint` values MAY be loaded ONLY IF the user explicitly supplies a local file path at runtime.

## 3. Terrain and Analytical Map Formulas

Terrain calculations operate on height matrices $H(x, z)$ queried directly from the Fabric Dedicated Server Bridge.

### 3.1 Heightmap and Elevation Map

Server heightmap inputs queried per column $(x, z)$:

- `MOTION_BLOCKING_NO_LEAVES`: solid ground surface excluding foliage (used as the default terrain surface for slope and buildability analysis).
- `WORLD_SURFACE`: highest non-air block, including trees and structures.
- `OCEAN_FLOOR`: solid floor beneath water columns.

Normalized elevation is computed as:

$$h_{\text{norm}}(x, z) = \frac{H(x, z) - H_{\min}}{H_{\max} - H_{\min}} \in [0, 1]$$

- The normalized value maps to a hypsometric elevation colormap anchored around sea level (blue below sea level, green for low land, yellow/brown for hills, white for high peaks).
- Hillshade is computed by deriving a unit surface normal vector from the height gradient and taking its dot product with a directional illumination vector at azimuth $315^\circ$ and altitude $45^\circ$.

### 3.2 Contour Map

- Contour polylines are extracted from $H(x, z)$ using Marching Squares at regular vertical intervals $\Delta y$.
- Example spacing: thin minor contour lines every `2` blocks and thick labeled major contour lines every `10` blocks (for example, `Y=72`).
- Contour maps are emitted as `SVG` and support overlaying planned structure footprints directly over elevation lines.

### 3.3 Slope Heatmap

Slope is computed on the `MOTION_BLOCKING_NO_LEAVES` height matrix using central finite differences:

$$g_x = \frac{H(x + 1, z) - H(x - 1, z)}{2}, \qquad g_z = \frac{H(x, z + 1) - H(x, z - 1)}{2}$$

$$\text{slope}(x, z) = \sqrt{g_x^2 + g_z^2}, \qquad \theta(x, z) = \arctan(\text{slope}(x, z))$$

Buildability color bands are defined as:

| Slope angle $\theta(x, z)$ | Color band | Interpretation |
|---|---|---|
| $\theta < 10^\circ$ | Green | Flat ground suitable for direct placement |
| $10^\circ \le \theta \le 25^\circ$ | Yellow | Mild slope requiring foundation or `beard_thin` adaptation |
| $\theta > 25^\circ$ | Orange–Red | Steep slope or cliff warning (overhang or deep cut risk) |

### 3.4 Terrain Curvature

Terrain curvature uses the discrete Laplacian operator on $H(x, z)$:

$$\nabla^2 H = H(x + 1, z) + H(x - 1, z) + H(x, z + 1) + H(x, z - 1) - 4H(x, z)$$

- $\nabla^2 H < 0$: convex landform (ridge or hilltop).
- $\nabla^2 H > 0$: concave landform (basin or valley, prone to water pooling).

### 3.5 Terrain Profile

- A terrain profile traverses the column sequence along segment $A(x_1, z_1) \to B(x_2, z_2)$ using 2D DDA grid traversal.
- The 2D profile plots horizontal distance along the segment against elevation `Y`.
- The plot distinguishes water columns, surface soil, stone, underground cave voids read from live chunk data, sea level, and an optional planned structure bounding overlay to visualize cut and fill volume.

## 4. Biome, Lighting, and Surface Maps

### 4.1 Biome Map

- Biomes are queried in 3D directly from `ServerLevel` either at the surface or at a specified `Y` slice to accurately represent 3D underground biomes in Minecraft 26.2+ (such as Sulfur Caves or Lush Caves).
- Rendering applies categorical colors per biome ID, draws boundary outlines between distinct biomes, and places biome ID labels near region centers.

### 4.2 Light and Mob-Spawn Heatmap

- Authoritative `(block_light, sky_light)` values are read from the server `LevelLightEngine`.
- Evaluation targets spawnable positions (solid block below with 2 air blocks above).
- Tiles with `block_light == 0` are highlighted in red as hostile mob-spawn risks, and the companion JSON lists their exact `(x, y, z)` coordinates.
- Visual darkness estimates from rendered pixels MUST NOT substitute for authoritative server light levels.

### 4.3 Surface Material Map

- Loaded columns are colored by their surface material category.
- Unloaded or ungenerated chunks MUST be rendered with a distinct hatching pattern and MUST NOT be rendered or treated as `air`.

## 5. Structure Multi-View, Cross-Section, and Occlusion Computation

### 5.1 Read-Only Cross-Section Clipping

- Horizontal (`Y`), vertical (`X`, `Z`), floor-by-floor, exploded floor, and component cutaway views apply in-memory clipping planes prior to raycasting or rasterization.
- Cross-section operations MUST be read-only and MUST NOT modify the Minecraft world.
- Cut boundaries are highlighted to separate sectioned faces from background faces.
- 2D `SVG` floor plans annotate directional arrows for `stairs`, `door`, and `jigsaw` blocks (including `name`, `target_pool`, and `facing`).

### 5.2 Occlusion Detection and Visual Coverage

- During 3D raycasting for each camera viewpoint, the first intersected voxel `(x, y, z)` along each ray sets `visible_mask[x, y, z] = True`.
- Taking the union of `visible_mask` across all rendered viewpoints and comparing it against the surface voxels of each `component` or `room` yields:
  - The visible surface percentage per `component` or `room`.
  - A list of completely occluded (`100%` hidden) regions.
  - Recommendations for additional camera viewpoints or cross-section coordinates needed to inspect hidden geometry.

## 6. Dual-Output Contract

Because structured data is the primary source of truth and images are visualization outputs, every rendering or terrain analysis tool MUST return both:

1. One or more visual artifacts (`PNG` and/or `SVG`).
2. A companion structured JSON summary tagged with `revision_id` containing the quantitative findings relevant to the tool (such as `min_y` and `max_y`, candidate flat build sites, coordinates of dark spawnable tiles, or per-component occlusion coverage).

## 7. Change History

| Version | Date | Status | Summary |
|---|---|---|---|
| 0.1.0 | 2026-12-31 | draft | Initial draft capturing the headless rendering pipeline, terrain math formulas, biome/light/surface maps, occlusion calculation, and dual-output contract. |
