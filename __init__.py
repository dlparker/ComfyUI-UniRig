import os
import sys
import logging

log = logging.getLogger("unirig")

log.info("loading...")
from comfy_env import register_nodes
log.info("calling register_nodes")
NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS = register_nodes()

WEB_DIRECTORY = "./web"
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

# ---------------------------------------------------------------------------
# Server routes — run in the main ComfyUI process (not the isolation env)
# ---------------------------------------------------------------------------
try:
    from aiohttp import web
    from server import PromptServer

    _MESH_EXTENSIONS = {'.obj', '.ply', '.stl', '.off', '.gltf', '.glb', '.dae', '.3ds', '.vtp', '.fbx'}

    @PromptServer.instance.routes.get("/unirig/mesh_files")
    async def _unirig_list_mesh_files(request):
        """Return the current list of mesh files from input/3d/ and input/."""
        try:
            import folder_paths
            files = folder_paths.get_filename_list("3d_mesh")
        except Exception:
            files = []
        return web.json_response({"files": sorted(files)})

    @PromptServer.instance.routes.post("/upload/mesh")
    async def _unirig_upload_mesh(request):
        """Accept a mesh file upload and save it to input/3d/."""
        import folder_paths

        upload_dir = os.path.join(folder_paths.get_input_directory(), "3d")
        os.makedirs(upload_dir, exist_ok=True)

        reader = await request.multipart()
        field = await reader.next()

        if field is None:
            return web.json_response({"error": "No file in request"}, status=400)

        filename = os.path.basename(field.filename or "")
        if not filename:
            return web.json_response({"error": "Missing filename"}, status=400)

        ext = os.path.splitext(filename)[1].lower()
        if ext not in _MESH_EXTENSIONS:
            return web.json_response({"error": f"Unsupported file type: {ext}"}, status=400)

        save_path = os.path.join(upload_dir, filename)
        with open(save_path, "wb") as f:
            while chunk := await field.read_chunk():
                f.write(chunk)

        # Invalidate folder_paths cache so the next listing re-scans the directory.
        try:
            if "3d_mesh" in folder_paths.filename_list_cache:
                del folder_paths.filename_list_cache["3d_mesh"]
        except Exception:
            pass

        return web.json_response({"name": filename, "subfolder": "3d", "type": "input"})

    log.info("UniRig mesh routes registered (/unirig/mesh_files, /upload/mesh)")

except Exception as e:
    log.warning("UniRig: failed to register mesh routes: %s", e)
