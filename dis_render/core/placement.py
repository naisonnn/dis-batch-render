"""Normalise the imported product and frame it for every camera (docs/DESIGN.md §6).

Only zoom (lens/ortho_scale) and shift_x/shift_y are changed. Camera positions, 
constraints and the target empty stay as in the template.
"""

# === imports ===
import bpy
import numpy as np

from mathutils import Matrix, Vector


# === apply a 4x4 matrix to an (n, 3) array of points ===
def _transform(points: np.ndarray, matrix) -> np.ndarray:
    m = np.array(matrix)
    return points @ m[:3, :3].T + m[:3, 3]
 

# === vertex positions of a mesh object in world coordinates ===
def world_vertices(obj: bpy.types.Object, depsgraph: bpy.types.Depsgraph) -> np.ndarray:
    """All vertex positions of a mesh object in a world space as an (n, 3) array."""
    evaluated = obj.evaluated_get(depsgraph)        # object as shown in the viewport
    mesh = evaluated.data
    count = len(mesh.vertices)
    coords = np.empty(count * 3, dtype=np.float32)  # flat buffer: x0, y0, z0, x1, ...
    mesh.vertices.foreach_get("co", coords)         # copy all coordinates in one call
    coords = coords.reshape(count, 3)               # one row per vertex
    return _transform(coords, evaluated.matrix_world)


# === all vertices of several objects as one array ===
def world_points(objects) -> np.ndarray:
    """World positions of all vertices of the given mesh objects as one (n, 3) array."""
    depsgraph = bpy.context.evaluated_depsgraph_get()   # evaluate once for all objects
    arrays = [world_vertices(obj, depsgraph) for obj in objects if obj.type == "MESH"]
    points = np.concatenate(arrays) if arrays else np.empty((0, 3))
    if len(points) == 0:
        raise ValueError("Keine Geometrie zum Vermessen gefunden")
    return points 


# === AABB of several objects in world coordinates ===
def world_bounds(objects) -> tuple[Vector, Vector]:
    """Lowest and highest corner (lo, hi) of all vertices of the given mesh objects."""
    points = world_points(objects)
    return Vector(points.min(axis=0)), Vector(points.max(axis=0))


# === get height of the studio floor ===
def floor_height(cyclorama: bpy.types.Object) -> float:
    """Z of the lowest cyclorama vertex (the floor the product stands on)"""
    lo, _hi = world_bounds([cyclorama])
    return lo.z


# === scale, centre and put the product object on the floor ===
def normalize(root: bpy.types.Object, floor_z: float, target_size: float) -> float:
    """Scale the product so its largest dimension equals target_size, centre it in XY
    and put its lowest point on the floor. Returns the scale factor applied."""
    lo, hi = world_bounds([root, *root.children_recursive])
    factor = target_size / max(hi - lo)                             # largest dimension
                                                                    # -> target_size
    pivot = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))    # bottom centre of
                                                                    # the product
    target = Vector((0.0, 0.0, floor_z))                            # where the bottom
                                                                    # centre goes
    root.matrix_world = (
        Matrix.Translation(target)      # 3. move it to the floor centre
        @ Matrix.Scale(factor, 4)       # 2. scale around the origin
        @ Matrix.Translation(-pivot)    # 1. move the bottom centre to the origin
        @ root.matrix_world
    )

    return factor


# === directions of world points as seen by a camera (independent of zoom and shift) ===
def image_plane_coords(camera: bpy.types.Object, points: np.ndarray, 
                       depsgraph: bpy.types.Depsgraph) -> tuple[np.ndarray, np.ndarray]:
    """Horizontal and vertical image-plane coordinates (a, b) of world points:
    perspective a = x/-z, b = y/-z; orthographic a = x, b = y (camera space)."""
    evaluated = camera.evaluated_get(depsgraph)                     # includes Track-To
    local = _transform(points, evaluated.matrix_world.normalized().inverted()) # world ->
                                                                               # camera
    if camera.data.type == "ORTHO":
        return local[:, 0], local[:, 1]
    depth = -local[:, 2]        # camera looks along its -Z axis
    return local[:, 0] / depth, local[:, 1] / depth


# === target product height in the image, from its slenderness === 
def target_height(slenderness: float, framing: dict) -> float:
    """Share of the image height for the product: height_min up to slenderness_low,
    height_max from slenderness_high, linear in between (docs/DESIGN.md §6)."""
    return float(np.interp(
        slenderness,
        [framing["slenderness_low"], framing["slenderness_high"]],
        [framing["height_min"], framing["height_max"]],
    ))


# === set the zoom factor k on a camera (perspective: lens, orthographic: ortho_scale) ===
def _set_zoom(camera: bpy.types.Object, k: float) -> None:
    data = camera.data
    if data.type == "ORTHO":
        data.ortho_scale = 1.0 / k
    else:
        data.lens = k * data.sensor_width


# === zoom and shift one camera so the product sits where the framing rules say ===
def frame_camera(camera: bpy.types.Object, a: np.ndarray, b: np.ndarray,
                 height: float, width_max: float, bottom: float, 
                 aspect: float) -> tuple[float, float]:
    """Zoom and shift the camera: product `height` of the image high but at most 
    `width_max` wide, centered horizontally, its lowest point at `bottom` (shares 0..1).
    Returns the (width, height) share the product gets."""
    k = min(height / (np.ptp(b) * aspect),      # zoom that gives the target height ...
            width_max / np.ptp(a))              # ... unless the product would get too wide
    _set_zoom(camera, k)
    camera.data.shift_x = k * (a.min() + a.max()) / 2               # centre horizontally
    camera.data.shift_y = k * b.min() - (bottom - 0.5) / aspect     # lowest point at `bottom`
    return float(k * np.ptp(a)), float(k * np.ptp(b) * aspect)      # (width, height) shares


# === top view: same scale as the front view, centered ===
def frame_top_view(camera: bpy.types.Object, a: np.ndarray, b: np.ndarray, width: float,
                   width_max: float, height_max: float, aspect: float) -> tuple[float, float]:
    """Zoom and centre the top view: product `width` of the image wide (its width in the
    front view, i.e the same scale), but at most width_max wide and height_max high.
    Returns the (width, height) share the product gets."""
    k = min(min(width, width_max) / np.ptp(a),          # same width as in the front view ...
            height_max / (np.ptp(b) * aspect))          # ... unless it gets too high
    _set_zoom(camera, k)
    camera.data.shift_x = k * (a.min() + a.max()) / 2   # centre horizontally
    camera.data.shift_y = k * (b.min() + b.max()) / 2   # centre vertically
    return float(k * np.ptp(a)), float(k * np.ptp(b) * aspect)


# === frame every enabled camera for the product under root ===
def frame_all(root: bpy.types.Object, scene: bpy.types.Scene, cameras: list,
              framing: dict) -> dict:
    """Frame all enabled cameras for the product under `root` (docs/DESIGN.md §6).
    `cameras` is cfg["cameras"], `framing` is cfg["framing"].
    Returns {camera name: (width, height) share} for log and sidecar."""
    aspect = scene.render.resolution_x / scene.render.resolution_y
    if aspect < 1:
        raise ValueError("Die Rahmung braucht Quer- oder Quadratformat (Breite ≥ Höhe)")
    points = world_points([root, *root.children_recursive])
    depsgraph = bpy.context.evaluated_depsgraph_get()

    # slenderness (-> target height) is measured in the reference view
    reference = scene.objects[framing["reference_camera"]]
    a, b = image_plane_coords(reference, points, depsgraph)
    height = target_height(np.ptp(b) / np.ptp(a), framing)

    shares = {}
    enabled = [c for c in cameras if c["enabled"]]
    # top view last: it takes its width from the reference view
    for cam_cfg in sorted(enabled, key=lambda c: c.get("top_view", False)):
        camera = scene.objects[cam_cfg["object"]]
        if camera.data.sensor_fit != "AUTO":
            raise ValueError(f"Camera {camera.name!r}: framing needs sensor fit AUTO")
        a, b = image_plane_coords(camera, points, depsgraph)
        if cam_cfg.get("top_view"):
            width = shares[reference.name][0] * framing["top_view_scale"]
            shares[camera.name] = frame_top_view(camera, a, b, width,
                                                 framing["top_view_width_max"],
                                                 framing["top_view_height_max"], aspect)
        else:
            shares[camera.name] = frame_camera(camera, a, b, height, framing["width_max"],
                                               framing["bottom"], aspect)
    return shares