import { app } from "../../scripts/app.js";

const MESH_ACCEPT = ".obj,.ply,.stl,.off,.gltf,.glb,.dae,.3ds,.vtp";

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

            // Upload button — opens a file picker, uploads to input/3d/ on the
            // server, then stores the returned filename in the string widget.
            const uploadBtn = node.addWidget("button", "↑ Upload Mesh File", null, () => {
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
                        meshWidget.value = data.name;
                        app.graph.setDirtyCanvas(true, true);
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
