import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs

ColumnLayout {
    id: page
    spacing: win.t.gap
    property var profile: ({})
    property string launchBaseline: ""
    property bool recalled: false
    readonly property bool launchDirty: !!profile.path && launchBaseline!==launchSnapshot()
    property var choices: []
    property string message: ""
    property string report: ""
    onLaunchDirtyChanged: report=""
    readonly property var rt: win.runtimeState
    readonly property bool narrow: width<460*win.zoom
    readonly property var samples: [
        ["temperature","Temperature · 0–2"], ["top_p","Top-p · 0–1"],
        ["top_k","Top-k · 0 disables"], ["min_p","Min-p · 0–1"],
        ["presence_penalty","Presence penalty · −2 to 2"], ["repeat_penalty","Repetition penalty"]]
    readonly property bool dirty: {
        const values=settings(win.s.cfg.prompt)
        return Object.keys(values).some(k=>values[k]!==win.s.cfg[k])
    }
    function settings(prompt) {
        return Object.assign({prompt:prompt, endpoint:endpoint.text.trim(), model:modelId.text.trim(),
            capacity:capacity.text.trim(), warnings:warnings.text.trim()},requests.values())
    }
    function reset() {
        const cfg=win.s.cfg
        endpoint.text=cfg.endpoint
        modelId.text=cfg.model
        capacity.text=cfg.capacity
        warnings.text=cfg.warnings
        requests.fill(cfg)
        select(rt.profiles.find(p=>p.path===(rt.loaded || cfg.model)) || rt.profiles[0] || {})
        recalled=false
        access.reset()
        choices=[]
        message=""
    }
    function select(p) {
        profile=p
        edit(p.path ? p : control.defaults(""))
        launchBaseline=launchSnapshot()
        presetName.text=""
        remove.confirming=false
    }
    function edit(p) {
        loading.fill(p)
        performance.fill(p)
        sampling.fill(p.sampling || {})
        embedding.checked=!!p.embedding
        port.text=p.port
        executable.text=p.executable || ""
        extra.text=p.extra || ""
        report=""
    }
    function config() {
        return Object.assign({path:profile.path, reasoning:embedding.checked, embedding:embedding.checked,
            sampling:sampling.values(), generation:requests.values(), port:Number(port.text),
            executable:executable.text.trim(), extra:extra.text.trim()},loading.values(),performance.values())
    }
    function launchSnapshot() {
        const c=config()
        delete c.generation
        return JSON.stringify(c)
    }
    function loadSelected() {
        const c=config()
        // Opening Settings shows live overrides. Keep the saved snapshot for a
        // new load unless the user recalled a preset or edited the overrides.
        if (!recalled && profile.generation &&
            Object.keys(c.generation).every(k=>c.generation[k]===win.s.cfg[k]))
            c.generation=profile.generation
        if (control.action("load",c)) select(rt.profiles.find(p=>p.path===profile.path))
    }
    function preset(op,name) {
        if (control.action("preset",{operation:op,config:config(),name:name || presetName.text})) {
            select(rt.profiles.find(p=>p.path===profile.path))
            recalled=true
            requests.fill(profile.generation || win.s.cfg)
            message="Selected profile · "+(profile.active || "Default")
        }
    }
    Connections {
        target: api
        function onDiscovered(url,names) { if (url===endpoint.text) page.choices=names }
        function onNotice(message) { if (page.visible) page.message=message }
    }
    Connections {
        target: control
        function onModelResult(url,name,error) {
            if (!error) Qt.callLater(function() {
                recalled=false
                endpoint.text=win.s.cfg.endpoint
                modelId.text=win.s.cfg.model
                capacity.text=win.s.cfg.capacity
                requests.fill(win.s.cfg)
            })
        }
    }
    FileDialog {
        id: file
        nameFilters: ["GGUF files (*.gguf)"]
        onAccepted: {
            const path=api.localPath(selectedFile)
            if (control.action("add",{path:path})) page.select(page.rt.profiles.find(p=>p.path===path))
        }
    }
    FolderDialog {
        id: folder
        onAccepted: if (control.action("add",{path:api.localPath(selectedFolder)}) && !page.profile.path)
                        page.select(page.rt.profiles[0])
    }
    FileDialog {
        id: binary
        title: "Choose a trusted llama-server executable"
        onAccepted: executable.text=api.localPath(selectedFile)
    }
    component Note: Caption {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        color: win.t.muted
    }
    component Buttons: GridLayout {
        Layout.fillWidth: true
        columns: page.width<300*win.zoom ? 1 : page.narrow ? 2 : 3
        columnSpacing: win.t.gap
        rowSpacing: win.t.gap
    }
    component Action: Btn {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        selected: true
    }
    component Fields: GridLayout {
        id: group
        required property var specs
        property string prefix: ""
        Layout.fillWidth: true
        columns: page.narrow ? 1 : 2
        uniformCellWidths: true
        columnSpacing: win.t.padding
        rowSpacing: win.t.gap
        function fill(data) {
            for (let i=0;i<entries.count;i++) {
                const key=specs[i][0]
                entries.itemAt(i).field.text=String(data[key] ?? "")
            }
        }
        function values() {
            let result={}
            for (let i=0;i<entries.count;i++) {
                const text=entries.itemAt(i).field.text.trim()
                result[specs[i][0]]=specs[i][2]==="number" && text!=="" ? Number(text) : text
            }
            return result
        }
        Repeater {
            id: entries
            model: group.specs
            ColumnLayout {
                required property var modelData
                property alias field: edit
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2
                Note { id: label; text: modelData[1] }
                Field {
                    id: edit
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    objectName: group.prefix+(modelData[3] || modelData[0])
                    Accessible.name: label.text
                    placeholderText: modelData[4] || ""
                    onTextEdited: page.report=""
                }
            }
        }
    }
    Section {
        key: "localModels"; title: "Local models"; expanded: true
        Note { text: win.s.cfg.name+"  ·  "+page.rt.status; color: win.t.accent }
        Repeater {
            model: page.rt.profiles
            Btn {
                required property var modelData
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                alignLeft: true
                text: modelData.path.split("/").pop()+"  ·  "+(modelData.active || "Default")
                hint: modelData.path
                selected: page.profile.path===modelData.path
                onClicked: {
                    page.select(modelData)
                    page.recalled=true
                    requests.fill(modelData.generation || win.s.cfg)
                }
            }
        }
        Buttons {
            Action { text: "Add GGUF…"; onClicked: file.open() }
            Action { text: "Add folder…"; onClicked: folder.open() }
        }
        Buttons {
            Action {
                objectName: "loadModel"; text: "Load"; primary: true
                enabled: !!page.profile.path && !page.rt.owned && !page.rt.working
                onClicked: page.loadSelected()
            }
            Action {
                objectName: "unloadModel"
                text: page.rt.status.startsWith("Loading") ? "Cancel load" : "Unload"
                enabled: page.rt.status.startsWith("Loading") || (page.rt.owned && !page.rt.working)
                onClicked: control.action(page.rt.working ? "cancel":"unload",{})
            }
        }
        Note { text: "Load uses the profile’s request overrides unless edited, saves the profile and starts a local server. Unload only stops a server started by Optime." }
    }
    Section {
        key: "modelLoading"; title: "Model loading"
        Note { text: "Launch settings take effect on the next load. Use Save profile to keep changes." }
        Fields {
            id: loading
            specs: [["context","Context tokens","number","modelCapacity"],["gpu","GPU layers","number"],
                    ["moe","CPU MoE layers","number"],["threads","CPU threads","number"]]
        }
        Action {
            id: embedding
            Layout.fillWidth: true
            checkable: true
            text: "CPU token embeddings · "+(checked ? "On" : "Off")
            onToggled: page.report=""
        }
        Action {
            text: "Apply Qwen launch defaults"
            onClicked: {
                const defaults=control.tuning(true)
                performance.fill(defaults)
                sampling.fill(defaults.sampling)
                embedding.checked=true
            }
        }
        Note { text: "Qwen sets CPU embeddings, cache types, performance, reasoning and server sampling below." }
    }
    Section {
        key: "performance"; title: "Memory and performance"
        Note { text: "Next load · Blank options use backend defaults. Cache types include f16, q8_0 and q4_0. Validate support in Diagnostics." }
        Fields {
            id: performance
            specs: [["cache_k","K cache"],["cache_v","V cache"],["mapping","Memory mapping · mmap / none / auto"],
                ["lazy","Lazy loading · on / off / auto"],["flash","Flash Attention · on / off / auto"],
                ["thinking","Reasoning · on / off / auto"],["batch","Batch size","number"],
                ["micro","Micro-batch size","number"],["batch_threads","Batch threads","","","Use CPU threads"]]
        }
    }
    Section {
        key: "generation"; title: "Generation"
        Note { text: "Next request · Save applies overrides to the current connection. Blank fields inherit the server defaults. External servers may support fewer parameters." }
        Fields { id: requests; specs: page.samples.concat([["max_tokens","Maximum output tokens","","tokens"]]) }
        Action { text: "Inherit all server defaults"; onClicked: requests.fill({}) }
        Note { text: "Local server defaults · Next load only. Blank fields use llama-server defaults." }
        Fields { id: sampling; prefix: "server_"; specs: page.samples }
    }
    Section {
        key: "profiles"; title: "Profiles"
        Note { text: "Per GGUF · Select to recall settings for the next load. Save profile stores launch settings and request overrides. Save below applies request overrides independently." }
        Repeater {
            model: page.profile.path ? Object.keys(page.profile.presets || {"Default":{}}) : []
            Btn {
                required property string modelData
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                alignLeft: true
                text: modelData
                selected: modelData===(page.profile.active || "Default")
                onClicked: page.preset("select",modelData)
            }
        }
        Field { id: presetName; objectName: "profileName"; Layout.fillWidth: true; placeholderText: "New profile name" }
        Buttons {
            enabled: !!page.profile.path
            Action { text: "Create"; objectName: "createProfile"; onClicked: page.preset("create") }
            Action { text: "Rename"; onClicked: page.preset("rename") }
            Action { text: "Duplicate"; onClicked: page.preset("duplicate") }
            Action { objectName: "saveProfile"; text: "Save profile"; primary: true; onClicked: page.preset("save") }
            Action { text: "Defaults"; onClicked: { page.recalled=true; page.edit(control.defaults(page.profile.path)); requests.fill({}) } }
            Action {
                id: remove
                property bool confirming: false
                text: confirming ? "Confirm delete" : "Delete"
                enabled: Object.keys(page.profile.presets || {}).length>1
                onClicked: if (confirming) page.preset("delete"); else confirming=true
            }
        }
    }
    Section {
        key: "backend"; title: "Backend and connection"
        Note { text: "Local launch · Choose a trusted llama-server. Blank uses "+(page.rt.server || "") }
        Field { id: executable; objectName: "executable"; Layout.fillWidth: true; placeholderText: "Default llama-server"; onTextChanged: page.report="" }
        Action { text: "Choose executable…"; onClicked: binary.open() }
        Note { text: "Local server port" }
        Field { id: port; objectName: "modelPort"; Layout.fillWidth: true; onTextChanged: page.report="" }
        Note { text: "Additional arguments · --poll N, --threads-http N, --metrics, --offline, --verbose, --no-cache-prompt" }
        Field { id: extra; Layout.fillWidth: true; placeholderText: "Optional launch arguments"; onTextChanged: page.report="" }
        Note { text: "API endpoint · External servers stay running when Optime closes." }
        Field { id: endpoint; objectName: "endpoint"; Layout.fillWidth: true; onTextChanged: page.choices=[] }
        Note { text: "Backend model ID" }
        Field { id: modelId; objectName: "modelId"; Layout.fillWidth: true }
        Buttons {
            Action { text: "Discover models"; onClicked: api.act("discover",{value:endpoint.text.trim()}) }
            Action {
                objectName: "connect"; text: "Connect"; enabled: !page.rt.working && !page.rt.owned
                onClicked: control.action("connect",{endpoint:endpoint.text.trim()})
            }
        }
        Repeater {
            model: page.choices
            Action {
                required property string modelData
                text: modelData; alignLeft: true
                onClicked: {modelId.text=text; page.choices=[]}
            }
        }
    }
    Section {
        key: "contextManagement"; title: "Context management"
        Note { text: "Optime detects context capacity automatically. Set a fallback for servers that do not report it." }
        Note { text: "Fallback context capacity" }
        Field { id: capacity; objectName: "capacity"; Layout.fillWidth: true; placeholderText: "Auto-detect" }
        Note { text: "Context warnings (%)" }
        Field { id: warnings; objectName: "warnings"; Layout.fillWidth: true; placeholderText: "75,90,95" }
    }
    Section {
        key: "workspace"; title: "Filesystem and web"
        Note { text: "Use Save access here to apply permission changes separately." }
        WorkspacePanel { id: access }
    }
    Section {
        key: "diagnostics"; title: "Diagnostics"
        Note { text: "Next local launch · Validate runs the selected executable with --help. Logs can contain private text." }
        TextEdit {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
            color: win.t.text; font.pixelSize: win.t.size
            text: page.profile.path ? control.preview(page.config()) : "Select a GGUF to preview the command."
        }
        Action { objectName: "validateBackend"; text: "Validate and refresh log"; onClicked: page.report=control.diagnostics(page.config()) }
        TextEdit {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
            color: win.t.muted; font.pixelSize: win.t.size
            text: page.report
        }
    }
}
