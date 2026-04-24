import { app } from "../../scripts/app.js";

const MESH_ACCEPT = ".obj,.ply,.stl,.off,.gltf,.glb,.dae,.3ds,.vtp";

async function fetchMeshFiles() {
    const resp = await fetch("/unirig/mesh_files");
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    return data.files ?? [];
}

async function uploadMeshFile(file) {
    const body = new FormData();
    body.append("file", file);
    const resp = await fetch("/upload/mesh", { method: "POST", body });
    if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.error ?? `HTTP ${resp.status}`);
    }
    return resp.json();
}

app.registerExtension({
    name: "UniRig.MeshUpload",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "UniRigLoadMesh") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;

        nodeType.prototype.onNodeCreated = function () {
            const r = onNodeCreated?.apply(this, arguments);
            const node = this;

            const meshWidget = this.widgets?.find(w => w.name === "mesh_file");
            if (!meshWidget) return r;

            // Refresh combo options from the live server list.
            // Pass selectFile to auto-select a specific entry after refresh (e.g. after upload).
            const refreshFiles = async (selectFile) => {
                let files;
                try {
                    files = await fetchMeshFiles();
                } catch (e) {
                    console.warn("[UniRig] Could not fetch mesh file list:", e);
                    return;
                }
                if (!files.length) return;

                meshWidget.options.values = files;
                if (selectFile && files.includes(selectFile)) {
                    meshWidget.value = selectFile;
                } else if (!files.includes(meshWidget.value)) {
                    meshWidget.value = files[0];
                }
                app.graph.setDirtyCanvas(true, true);
            };

            // Populate immediately on node creation — bypasses the stale frozen
            // list that comfy_env bakes into the proxy class at install time.
            refreshFiles();

            // Refresh button — re-scans the server for files added outside the UI.
            const refreshBtn = node.addWidget("button", "⟳ Refresh Files", null, () => {
                refreshFiles().catch(e => console.error("[UniRig] Refresh failed:", e));
            });
            refreshBtn.serialize = false;

            // Upload button — opens a file picker, uploads to input/3d/, then refreshes.
            const uploadBtn = node.addWidget("button", "↑ Upload Mesh", null, () => {
                const input = document.createElement("input");
                input.type = "file";
                input.accept = MESH_ACCEPT;
                document.body.appendChild(input);

                input.onchange = async () => {
                    const file = input.files[0];
                    document.body.removeChild(input);
                    if (!file) return;
                    try {
                        const data = await uploadMeshFile(file);
                        await refreshFiles(data.name);
                    } catch (e) {
                        console.error("[UniRig] Mesh upload failed:", e);
                        alert(`Mesh upload failed: ${e.message}`);
                    }
                };

                input.click();
            });
            uploadBtn.serialize = false;

            return r;
        };
    },
});
