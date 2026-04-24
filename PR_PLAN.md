# PR Plan — UniRigLoadMesh File List Fix

## Branch
`fix/load-mesh-file-list`

## What this PR fixes
`UniRigLoadMesh` always showed the same static file list no matter what files were
present in the input folder. Root causes:

1. `INPUT_TYPES` scanned `input/3d/` once at server startup and baked the result
   into the dropdown — it never updated when files were added or removed.
2. The `source_folder` toggle ("input" / "output") had no effect — `INPUT_TYPES`
   always called `get_mesh_files_from_input()` unconditionally.
3. `IS_CHANGED` was wired to the wrong problem; it controls node re-execution, not
   dropdown content.
4. The demo files copied by `prestartup_script.py` to `input/3d/` persist on disk
   even if you comment out the copy — they stay in the list until manually deleted.

## What changed
- Registered `input/3d/` and `input/` under the `"3d_mesh"` folder name in
  `folder_paths` at module load, with the supported mesh extensions.
- `INPUT_TYPES` now calls `folder_paths.get_filename_list("3d_mesh")`, which has
  real mtime-based cache invalidation — the list updates correctly when the user
  clicks the global Refresh button after adding or removing files.
- `load_mesh` resolves filenames via `folder_paths.get_full_path()`, searching
  `input/3d/` first then `input/` root, with an absolute-path fallback.
- Removed `get_mesh_files_from_input`, `get_mesh_files_from_output` (dead code).
- Removed the broken `source_folder` dropdown.
- `IS_CHANGED` now correctly tracks the selected file's mtime.

## ⚠️ Breaking change — note for PR description
Removing `source_folder` changes the node's input signature. Any saved workflow
JSON containing a `UniRigLoadMesh` node will have a stale `source_folder` widget
value. ComfyUI will silently discard unrecognised widget values on load, so the
node will still work — but the previously selected file will not be restored, and
the user will need to reselect it. Call this out clearly in the PR body.

## What this PR does NOT do
- Add upload-from-disk support (file picker button like Load Image) — that needs
  frontend JavaScript and a server upload route; planned for a separate branch.
- Support loading from the output folder — the `source_folder` design is
  incompatible with how ComfyUI combo widgets work. A separate
  `UniRigLoadMeshFromOutput` node would be the right approach if needed.
