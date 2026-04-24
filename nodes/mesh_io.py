"""
UniRig Mesh I/O Nodes - Load and save mesh files
"""

import os
import subprocess
import tempfile
import numpy as np
import trimesh
import igl
from pathlib import Path
from typing import Tuple, Optional

# Supported mesh extensions
MESH_EXTENSIONS = {'.obj', '.ply', '.stl', '.off', '.gltf', '.glb', '.dae', '.3ds', '.vtp'}
MESH_FOLDER_NAME = "3d_mesh"

# ComfyUI folder paths — register mesh input folders so get_filename_list()
# handles cache invalidation automatically (mtime-based, refreshes on demand).
try:
    import folder_paths
    COMFYUI_INPUT_FOLDER = folder_paths.get_input_directory()
    COMFYUI_OUTPUT_FOLDER = folder_paths.get_output_directory()

    # Register input/3d first (preferred location), then input/ root as fallback.
    # folder_paths.get_full_path() will search them in this order.
    _input_3d = os.path.join(COMFYUI_INPUT_FOLDER, "3d")
    folder_paths.add_model_folder_path(MESH_FOLDER_NAME, _input_3d)
    folder_paths.add_model_folder_path(MESH_FOLDER_NAME, COMFYUI_INPUT_FOLDER)
    folder_paths.folder_names_and_paths[MESH_FOLDER_NAME][1].update(MESH_EXTENSIONS)
    HAS_FOLDER_PATHS = True
except Exception:
    COMFYUI_INPUT_FOLDER = None
    COMFYUI_OUTPUT_FOLDER = None
    HAS_FOLDER_PATHS = False

# Import LIB_DIR from base module
try:
    from .base import LIB_DIR
except ImportError:
    from base import LIB_DIR
import logging

log = logging.getLogger("unirig")

def load_fbx_with_blender(file_path: str) -> Tuple[Optional[trimesh.Trimesh], str]:
    """
    FBX loading is no longer supported via Blender.

    Args:
        file_path: Path to FBX file

    Returns:
        Tuple of (None, error_message)
    """
    return None, (
        "FBX file format is not directly supported.\n\n"
        "Please convert your FBX to GLB/OBJ format using Blender or other software,\n"
        "then load the converted file."
    )


def load_mesh_file(file_path: str) -> Tuple[Optional[trimesh.Trimesh], str]:
    """
    Load a mesh from file.

    Ensures the returned mesh has only triangular faces and is properly processed.

    Args:
        file_path: Path to mesh file (OBJ, PLY, STL, OFF, FBX, etc.)

    Returns:
        Tuple of (mesh, error_message)
    """
    if not os.path.exists(file_path):
        return None, f"File not found: {file_path}"

    # Check file extension - FBX requires Blender (use os.path for Windows compatibility)
    _, ext = os.path.splitext(file_path)
    ext = ext.lower()
    log.info("File extension detected: '%s'", ext)

    if ext == '.fbx':
        log.info("Detected FBX file, using Blender loader")
        return load_fbx_with_blender(file_path)

    try:
        log.info("Loading: %s", file_path)

        # Try to load with trimesh first (supports many formats)
        # Do NOT use force='mesh' as it can lose visual/texture data during Scene-to-mesh conversion
        # Use process=False and maintain_order=True to preserve mesh.visual (textures/materials)
        loaded = trimesh.load(file_path, process=False, maintain_order=True)

        log.info(f"Loaded type: {type(loaded).__name__}")

        # Debug: Check visual data immediately after load
        if isinstance(loaded, trimesh.Scene):
            log.info(f"Scene has {len(loaded.geometry)} geometries")
            for name, geom in loaded.geometry.items():
                if hasattr(geom, 'visual'):
                    log.info(f"Geometry '{name}': visual type = {type(geom.visual).__name__}")
                    if hasattr(geom.visual, 'material'):
                        mat = geom.visual.material
                        log.info(f"Material: {type(mat).__name__}")
                        if hasattr(mat, 'baseColorTexture') and mat.baseColorTexture is not None:
                            log.info(f"Has baseColorTexture: {mat.baseColorTexture.shape if hasattr(mat.baseColorTexture, 'shape') else 'yes'}")
                        if hasattr(mat, 'image') and mat.image is not None:
                            log.info(f"Has image: {mat.image.size if hasattr(mat.image, 'size') else 'yes'}")
        else:
            if hasattr(loaded, 'visual'):
                log.info(f"Mesh visual type: {type(loaded.visual).__name__}")
                if hasattr(loaded.visual, 'material'):
                    mat = loaded.visual.material
                    log.info(f"Material: {type(mat).__name__}")

        # Handle case where trimesh.load returns a Scene instead of a mesh
        if isinstance(loaded, trimesh.Scene):
            log.info(f"Converting Scene to single mesh (scene has {len(loaded.geometry)} geometries)")
            # Use dump with concatenate=True to merge geometries while preserving visual data
            mesh = loaded.dump(concatenate=True)
            log.info(f"After dump(): visual type = {type(mesh.visual).__name__ if hasattr(mesh, 'visual') else 'None'}")
            if hasattr(mesh, 'visual') and hasattr(mesh.visual, 'material'):
                log.info(f"After dump(): material = {type(mesh.visual.material).__name__}")
        else:
            mesh = loaded

        if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            return None, f"Failed to read mesh or mesh is empty: {file_path}"

        log.info(f"Initial mesh: {len(mesh.vertices)} vertices, {len(mesh.faces)} faces")

        # Debug: Check visual after initial processing
        if hasattr(mesh, 'visual'):
            log.info(f"Visual type: {type(mesh.visual).__name__}")
            if hasattr(mesh.visual, 'uv') and mesh.visual.uv is not None:
                log.info("Has UV coords: %s", mesh.visual.uv.shape)
            if hasattr(mesh.visual, 'material') and mesh.visual.material is not None:
                mat = mesh.visual.material
                log.info(f"Material type: {type(mat).__name__}")
                if hasattr(mat, 'baseColorTexture') and mat.baseColorTexture is not None:
                    log.info("Has baseColorTexture!")
                if hasattr(mat, 'image') and mat.image is not None:
                    log.info("Has image texture!")
        else:
            log.warning("WARNING: No visual attribute on mesh!")

        # Ensure mesh is properly triangulated
        if hasattr(mesh, 'faces') and len(mesh.faces) > 0:
            # Check if faces are triangular
            if mesh.faces.shape[1] != 3:
                log.warning("Warning: Mesh has non-triangular faces, triangulating...")
                # Use process=False to preserve mesh.visual (textures/materials)
                mesh = trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces, process=False, maintain_order=True)
                log.info(f"After triangulation: {len(mesh.vertices)} vertices, {len(mesh.faces)} faces")

        # Count before cleanup
        verts_before = len(mesh.vertices)
        faces_before = len(mesh.faces)

        # NOTE: We do NOT call mesh.merge_vertices() here as it destroys mesh.visual (textures/materials)

        # Remove duplicate and degenerate faces (trimesh 4.x compatible)
        # unique_faces() returns boolean mask of non-duplicate faces
        # nondegenerate_faces() returns boolean mask of non-degenerate faces
        unique_mask = mesh.unique_faces()
        nondegenerate_mask = mesh.nondegenerate_faces()
        valid_faces_mask = unique_mask & nondegenerate_mask
        if not valid_faces_mask.all():
            mesh.update_faces(valid_faces_mask)

        verts_after = len(mesh.vertices)
        faces_after = len(mesh.faces)

        if verts_before != verts_after or faces_before != faces_after:
            log.info("Cleanup: %s->%s vertices, %s->%s faces", verts_before, verts_after, faces_before, faces_after)
            log.info("Removed: %s duplicate vertices, %s bad faces", verts_before - verts_after, faces_before - faces_after)

        # Store file metadata
        mesh.metadata['file_path'] = file_path
        mesh.metadata['file_name'] = os.path.basename(file_path)
        mesh.metadata['file_format'] = os.path.splitext(file_path)[1].lower()

        log.info(f"Successfully loaded: {len(mesh.vertices)} vertices, {len(mesh.faces)} faces")
        return mesh, ""

    except Exception as e:
        log.info(f"Trimesh failed: {str(e)}, trying libigl fallback...")
        # Fallback to libigl
        try:
            v, f = igl.read_triangle_mesh(file_path)
            if v is None or f is None or len(v) == 0 or len(f) == 0:
                return None, f"Failed to read mesh: {file_path}"

            log.info(f"libigl loaded: {len(v)} vertices, {len(f)} faces")

            # Use process=False to preserve mesh.visual (textures/materials)
            mesh = trimesh.Trimesh(vertices=v, faces=f, process=False, maintain_order=True)

            # Count before cleanup
            verts_before = len(mesh.vertices)
            faces_before = len(mesh.faces)

            # NOTE: We do NOT call mesh.merge_vertices() here as it destroys mesh.visual (textures/materials)

            # Remove duplicate and degenerate faces (trimesh 4.x compatible)
            unique_mask = mesh.unique_faces()
            nondegenerate_mask = mesh.nondegenerate_faces()
            valid_faces_mask = unique_mask & nondegenerate_mask
            if not valid_faces_mask.all():
                mesh.update_faces(valid_faces_mask)

            verts_after = len(mesh.vertices)
            faces_after = len(mesh.faces)

            if verts_before != verts_after or faces_before != faces_after:
                log.info("Cleanup: %s->%s vertices, %s->%s faces", verts_before, verts_after, faces_before, faces_after)

            # Store metadata
            mesh.metadata['file_path'] = file_path
            mesh.metadata['file_name'] = os.path.basename(file_path)
            mesh.metadata['file_format'] = os.path.splitext(file_path)[1].lower()

            log.info(f"Successfully loaded via libigl: {len(mesh.vertices)} vertices, {len(mesh.faces)} faces")
            return mesh, ""
        except Exception as e2:
            log.info("Both loaders failed!")
            return None, f"Error loading mesh: {str(e)}; Fallback error: {str(e2)}"


def save_mesh_file(mesh: trimesh.Trimesh, file_path: str) -> Tuple[bool, str]:
    """
    Save a mesh to file.

    Args:
        mesh: Trimesh object
        file_path: Output file path

    Returns:
        Tuple of (success, error_message)
    """
    if not isinstance(mesh, trimesh.Trimesh):
        return False, "Input must be a trimesh.Trimesh object"

    if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
        return False, "Mesh is empty"

    try:
        # Ensure output directory exists
        output_dir = os.path.dirname(file_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

        # Export the mesh
        mesh.export(file_path)

        return True, ""

    except Exception as e:
        return False, f"Error saving mesh: {str(e)}"


class UniRigLoadMesh:
    """
    Load a mesh from the ComfyUI input folder (OBJ, PLY, GLB, STL, OFF, etc.)
    Scans input/3d/ first, then the input/ root. The file list is managed by
    ComfyUI's folder_paths system, so it refreshes automatically when files
    are added or removed (click the global Refresh button in the UI).
    """

    @classmethod
    def INPUT_TYPES(cls):
        if HAS_FOLDER_PATHS:
            import folder_paths as fp
            mesh_files = fp.get_filename_list(MESH_FOLDER_NAME)
        else:
            mesh_files = []

        if not mesh_files:
            mesh_files = ["No mesh files found"]

        return {
            "required": {
                "mesh_file": (mesh_files, {
                    "tooltip": "Mesh file to load from input/3d/ or input/. Click Refresh to update the list."
                }),
            },
        }

    RETURN_TYPES = ("TRIMESH",)
    RETURN_NAMES = ("mesh",)
    FUNCTION = "load_mesh"
    CATEGORY = "UniRig/IO"

    @classmethod
    def IS_CHANGED(cls, mesh_file):
        """Re-execute when the selected file's content changes."""
        if HAS_FOLDER_PATHS:
            import folder_paths as fp
            full_path = fp.get_full_path(MESH_FOLDER_NAME, mesh_file)
            if full_path and os.path.exists(full_path):
                return os.path.getmtime(full_path)
        return mesh_file

    def load_mesh(self, mesh_file):
        """
        Load mesh from file.

        Resolves the filename against the registered 3d_mesh folder paths
        (input/3d/ then input/) using folder_paths.

        Args:
            mesh_file: Filename relative to one of the registered mesh folders

        Returns:
            tuple: (trimesh.Trimesh,)
        """
        if not mesh_file or mesh_file.strip() == "":
            raise ValueError("No mesh file selected")

        full_path = None

        if HAS_FOLDER_PATHS:
            import folder_paths as fp
            full_path = fp.get_full_path(MESH_FOLDER_NAME, mesh_file)

        if full_path is None:
            # Fallback: try as an absolute path
            if os.path.exists(mesh_file):
                full_path = mesh_file
            else:
                searched = []
                if COMFYUI_INPUT_FOLDER:
                    searched += [
                        os.path.join(COMFYUI_INPUT_FOLDER, "3d", mesh_file),
                        os.path.join(COMFYUI_INPUT_FOLDER, mesh_file),
                    ]
                raise ValueError(
                    f"Mesh file not found: '{mesh_file}'\n"
                    + ("Searched in:\n" + "\n".join(f"  - {p}" for p in searched) if searched else "")
                )

        loaded_mesh, error = load_mesh_file(full_path)

        if loaded_mesh is None:
            raise ValueError(f"Failed to load mesh: {error}")

        log.info("Loaded: %s vertices, %s faces", len(loaded_mesh.vertices), len(loaded_mesh.faces))

        return (loaded_mesh,)


class UniRigSaveMesh:
    """
    Save a mesh to file (OBJ, PLY, STL, OFF, etc.)
    Supports all formats provided by trimesh.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "trimesh": ("TRIMESH",),
                "file_path": ("STRING", {
                    "default": "output.obj",
                    "multiline": False
                }),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("status",)
    FUNCTION = "save_mesh"
    CATEGORY = "UniRig/IO"
    OUTPUT_NODE = True

    def save_mesh(self, trimesh, file_path):
        """
        Save mesh to file.

        Saves to ComfyUI's output folder if path is relative, otherwise uses absolute path.

        Args:
            trimesh: trimesh.Trimesh object
            file_path: Output file path (relative to output folder or absolute)

        Returns:
            tuple: (status_message,)
        """
        if not file_path or file_path.strip() == "":
            raise ValueError("File path cannot be empty")

        # Debug: Check what we received
        log.info(f"Received mesh type: {type(trimesh)}")
        if trimesh is None:
            raise ValueError("Cannot save mesh: received None instead of a mesh object. Check that the previous node is outputting a mesh.")

        # Check if mesh has data
        try:
            vertex_count = len(trimesh.vertices) if hasattr(trimesh, 'vertices') else 0
            face_count = len(trimesh.faces) if hasattr(trimesh, 'faces') else 0
            log.info("Mesh has %s vertices, %s faces", vertex_count, face_count)

            if vertex_count == 0 or face_count == 0:
                raise ValueError(
                    f"Cannot save empty mesh (vertices: {vertex_count}, faces: {face_count}). "
                    "Check that the previous node is producing valid geometry."
                )
        except Exception as e:
            raise ValueError(f"Error checking mesh properties: {e}. Received object may not be a valid mesh.")

        # Determine full output path
        full_path = file_path

        # If path is relative and we have output folder, use it
        if not os.path.isabs(file_path) and COMFYUI_OUTPUT_FOLDER is not None:
            full_path = os.path.join(COMFYUI_OUTPUT_FOLDER, file_path)
            log.info("Saving to output folder: %s", file_path)
        else:
            log.info("Saving to: %s", file_path)

        # Save the mesh
        success, error = save_mesh_file(trimesh, full_path)

        if not success:
            raise ValueError(f"Failed to save trimesh: {error}")

        status = f"Successfully saved mesh to: {full_path}\n"
        status += f"  Vertices: {len(trimesh.vertices)}\n"
        status += f"  Faces: {len(trimesh.faces)}"

        log.info("%s", status)

        return (status,)
