import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs

ColumnLayout {
    id: page
    spacing: win.t.gap
    readonly property var tabs: [
        ["localModels","Model"],["performance","Performance"],["generation","Generation"],["profiles","Profiles"],
        ["backend","Connection"],["contextManagement","Context"],["workspace","Permissions"],["diagnostics","Diagnostics"]]
    property string tab: "localModels"
    property bool serverSampling: false
    property bool ready: false
    property string inspected: ""
    property string backendError: ""
    property var available: ({})
    property bool probing: false
    readonly property bool checked: inspected===executable.text && !!available.mapping
    readonly property var errors: ready ? control.formErrors(config(),settings(""),checked) : ({})
    readonly property bool appInvalid: !!(errors.endpoint || errors.model || errors.contextManagement ||
        samples.concat([["max_tokens"]]).some(s=>errors[s[0]]))
    readonly property bool valid: !!profile.path && checked && !problem
    readonly property bool hasModel: !!profile.path
    readonly property var groups: ({
        localModels: ["localModels","context","gpu","moe","threads"],
        performance: ["mapping","lazy","flash","thinking","cache_k","cache_v","batch","micro","batch_threads"],
        generation: samples.map(s=>s[0]).concat(samples.map(s=>"server_"+s[0])).concat(["max_tokens"]),
        backend: ["backend","endpoint","model","extra","port"],
        contextManagement: ["contextManagement"]
    })
    function issue(key) {
        if (errors[key]) return errors[key]
        if (key==="backend" && profile.path && !checked)
            return backendError || (probing ? "Checking executable…" : "Check the selected executable")
        if (checked && available[key] && !available[key].includes(config()[key]))
            return "Unsupported "+key.replace("_"," ")+" · "+config()[key]
        return ""
    }
    function badTab(key) { return (groups[key] || []).some(k=>issue(k)) }
    readonly property string problem: {
        if (!ready) return ""
        for (const t of tabs) {
            for (const k of groups[t[0]] || []) {
                const why=issue(k)
                if (why) return t[1]+" · "+why
            }
        }
        return ""
    }
    function inspect() {
        if (probing) return
        available={}
        backendError=""
        probing=true
        control.inspectBackend(executable.text)
    }
    function updateBackend() {
        if (!ready || !visible || !profile.path || checked || probing) return
        if (!executable.text) inspect()
    }
    onVisibleChanged: updateBackend()
    onTabChanged: message=""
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
        ready=false
        tab="localModels"
        serverSampling=false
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
        ready=true
        updateBackend()
    }
    function select(p) {
        profile=p
        edit(p.path ? p : control.defaults(""))
        launchBaseline=launchSnapshot()
        presetName.text=""
        remove.confirming=false
        updateBackend()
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
            sampling:sampling.values(), generation:requests.values(), port:/^[0-9]+$/.test(port.text) ? Number(port.text) : port.text,
            executable:executable.text.trim(), extra:extra.text.trim()},loading.values(),performance.values())
    }
    function launchSnapshot() {
        const c=config()
        delete c.generation
        return JSON.stringify(c)
    }
    function loadSelected() {
        if (!valid) return
        const c=config()
        // Opening Settings shows live overrides. Keep the saved snapshot for a
        // new load unless the user recalled a preset or edited the overrides.
        if (!recalled && profile.generation &&
            Object.keys(c.generation).every(k=>c.generation[k]===win.s.cfg[k]))
            c.generation=profile.generation
        if (control.action("load",c)) select(rt.profiles.find(p=>p.path===profile.path))
    }
    function preset(op,name) {
        if (["save","create","duplicate"].includes(op) && !valid) return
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
        function onBackendReady(path,options,error) {
            page.probing=false
            if (path!==executable.text) { page.updateBackend(); return }
            page.inspected=path
            page.available=options
            page.backendError=error
        }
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
        onAccepted: {
            const path=api.localPath(selectedFolder)
            if (control.action("add",{path:path}) && !page.profile.path)
                page.select(page.rt.profiles[0])
        }
    }
    FileDialog {
        id: binary
        title: "Choose a trusted llama-server executable"
        onAccepted: {
            const path=api.localPath(selectedFile)
            if (!path) { page.message="Choose a local executable"; return }
            executable.text=path
            page.inspect()
        }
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
    component Input: Field {
        property string error: ""
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        padding: 7*win.zoom
        implicitHeight: 34*win.zoom
        onTextChanged: page.report=""
        background: Rectangle {
            radius: win.t.radius
            color: win.t.surface
            border.width: parent.activeFocus ? 2 : win.t.line
            border.color: parent.error ? win.t.danger : parent.activeFocus ? win.t.accent : win.t.border
        }
    }
    component ErrorNote: Note {
        visible: !!text
        color: win.t.danger
        font.pixelSize: win.t.size-win.zoom
    }
    component Fields: GridLayout {
        id: group
        required property var specs
        property string prefix: ""
        Layout.fillWidth: true
        columns: page.narrow ? 1 : page.width>610*win.zoom && specs.length>=6 ? 3 : 2
        uniformCellWidths: true
        columnSpacing: win.t.padding
        rowSpacing: win.t.gap
        function fill(data) {
            for (let i=0;i<entries.count;i++) {
                const row=entries.itemAt(i)
                row.setValue(String(data[row.key] ?? ""))
            }
        }
        function values() {
            let result={}
            for (let i=0;i<entries.count;i++) {
                const row=entries.itemAt(i)
                result[row.key]=row.value
            }
            return result
        }
        Repeater {
            id: entries
            model: group.specs
            ColumnLayout {
                id: row
                required property var modelData
                readonly property string key: modelData[0]
                readonly property string name: group.prefix+(modelData[3] || key)
                readonly property bool finite: modelData[2]==="choice"
                readonly property bool integer: modelData[2]==="number" || ["batch_threads","max_tokens","top_k"].includes(key)
                readonly property var value: finite ? selectBox.value :
                    modelData[2]==="number" && /^[0-9]+$/.test(edit.text) ? Number(edit.text) : edit.text
                readonly property string error: page.issue(group.prefix+key)
                function setValue(value) {
                    if (finite) selectBox.value=value
                    else edit.text=value
                }
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.alignment: Qt.AlignTop
                spacing: 2
                Note { id: label; text: row.modelData[1] }
                OptionPicker {
                    id: selectBox
                    visible: row.finite
                    objectName: row.finite ? row.name : ""
                    model: page.checked ? page.available[row.key] || [""] : []
                    enabled: page.checked && (count>1 || !!value)
                    invalid: !!row.error
                    Accessible.name: label.text
                    onChosen: choice=>{ selectBox.value=choice; page.report="" }
                }
                Input {
                    id: edit
                    visible: !row.finite
                    objectName: row.finite ? "" : row.name
                    error: row.error
                    Accessible.name: label.text
                    placeholderText: row.modelData[4] || (row.modelData[2]==="number" ? "Required" : "Inherit")
                    validator: RegularExpressionValidator {
                        regularExpression: row.integer ? /[0-9]*/ :
                            row.key==="presence_penalty" ? /(-?([0-9]+(\.[0-9]*)?|\.[0-9]+))?/ : /([0-9]+(\.[0-9]*)?|\.[0-9]+)?/
                    }
                }
                ErrorNote { text: row.error }
            }
        }
    }
    ColumnLayout {
        visible: page.tab==="localModels"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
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
            columns: page.width>=530*win.zoom ? 4 : 2
            Action { text: "Add GGUF…"; onClicked: file.open() }
            Action { text: "Add folder…"; onClicked: folder.open() }
            Action {
                objectName: "loadModel"; text: "Load"; primary: true
                enabled: page.valid && !page.rt.owned && !page.rt.working
                onClicked: page.loadSelected()
            }
            Action {
                objectName: "unloadModel"
                text: page.rt.status.startsWith("Loading") ? "Cancel load" : "Unload"
                enabled: page.rt.status.startsWith("Loading") || (page.rt.owned && !page.rt.working)
                onClicked: control.action(page.rt.working ? "cancel":"unload",{})
            }
        }
        Note { text: page.hasModel ? "Next load" : "Choose a GGUF to edit local settings." }
        Fields {
            id: loading
            enabled: page.hasModel
            columns: page.width>=620*win.zoom ? 4 : page.narrow ? 1 : 2
            specs: [["context","Context tokens","number","modelCapacity"],["gpu","GPU layers","number"],
                    ["moe","CPU MoE layers","number"],["threads","CPU threads","number"]]
        }
        Buttons {
            enabled: page.hasModel
            columns: page.narrow ? 1 : 2
            Action {
                id: embedding
                Layout.fillWidth: true
                checkable: true
                text: "CPU token embeddings · "+(checked ? "On" : "Off")
                onToggled: page.report=""
            }
            Action {
                text: "Qwen defaults"
                hint: "Apply Qwen cache, CPU embeddings, performance, reasoning and server sampling"
                onClicked: {
                    const defaults=control.tuning(true)
                    performance.fill(defaults)
                    sampling.fill(defaults.sampling)
                    embedding.checked=true
                }
            }
        }
    }
    ColumnLayout {
        visible: page.tab==="performance"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
        Note { text: page.hasModel ? "Local server · next load" : "Choose a GGUF on the Model page." }
        Fields {
            id: performance
            enabled: page.hasModel
            specs: [["cache_k","K cache","choice"],["cache_v","V cache","choice"],["mapping","Memory mapping","choice"],
                ["lazy","Lazy loading","choice"],["flash","Flash Attention","choice"],
                ["thinking","Reasoning","choice"],["batch","Batch size","number"],
                ["micro","Micro-batch size","number"],["batch_threads","Batch threads","","","Use CPU threads"]]
        }
    }
    ColumnLayout {
        visible: page.tab==="generation"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
        Buttons {
            columns: page.narrow ? 1 : 2
            Action { text: "Request overrides"; selected: !page.serverSampling; onClicked: page.serverSampling=false }
            Action { enabled: page.hasModel; text: "Server defaults"; selected: page.serverSampling; onClicked: page.serverSampling=true }
        }
        Note { text: page.serverSampling ? "Next local load · blank uses backend defaults" : "Next request · blank inherits the running server’s defaults" }
        Fields { id: requests; visible: !page.serverSampling; specs: page.samples.concat([["max_tokens","Max output tokens","","tokens"]]) }
        Btn { visible: !page.serverSampling; text: "Clear overrides"; ink: win.t.accent; onClicked: requests.fill({}) }
        Fields { id: sampling; enabled: page.hasModel; visible: page.serverSampling; prefix: "server_"; specs: page.samples }
    }
    ColumnLayout {
        visible: page.tab==="profiles"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
        Note { text: page.profile.path ? page.profile.path.split("/").pop() : "Select a model first" }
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
        Input { id: presetName; maximumLength: 64; objectName: "profileName"; Layout.fillWidth: true; placeholderText: "New profile name" }
        Buttons {
            enabled: !!page.profile.path
            Action { enabled: page.valid && !!presetName.text.trim(); text: "Create"; objectName: "createProfile"; onClicked: page.preset("create") }
            Action { enabled: !!presetName.text.trim(); text: "Rename"; onClicked: page.preset("rename") }
            Action { enabled: page.valid && !!presetName.text.trim(); text: "Duplicate"; onClicked: page.preset("duplicate") }
            Action { enabled: page.valid; objectName: "saveProfile"; text: "Save profile"; primary: true; onClicked: page.preset("save") }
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
    ColumnLayout {
        visible: page.tab==="backend"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
        Note { text: page.hasModel ? "Local llama-server" : "Select a GGUF to configure a local server." }
        Input {
            id: executable; objectName: "executable"; readOnly: true
            placeholderText: page.rt.server || "Default llama-server"
            onTextChanged: { page.backendError=""; page.report="" }
        }
        Buttons {
            Action { text: "Choose executable…"; enabled: page.hasModel && !page.probing; onClicked: binary.open() }
            Action { text: "Use default"; enabled: !!executable.text && !page.probing; onClicked: { executable.text=""; page.inspect() } }
            Action { text: page.probing ? "Checking…" : "Check support"; enabled: !page.probing; onClicked: page.inspect() }
        }
        ErrorNote { text: page.issue("backend") }
        GridLayout {
            columns: page.narrow ? 1 : 2
            Layout.fillWidth: true
            ColumnLayout {
                Layout.preferredWidth: 142*win.zoom
                Layout.fillWidth: page.narrow
                Note { text: "Port" }
                Input { id: port; enabled: page.hasModel; objectName: "modelPort"; error: page.issue("port"); validator: RegularExpressionValidator { regularExpression: /[0-9]+/ } }
                ErrorNote { text: port.error }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Note { text: "Additional launch arguments" }
                Input {
                    id: extra
                    enabled: page.hasModel
                    error: page.issue("extra")
                    placeholderText: "Optional"
                    ToolTip.visible: hovered || activeFocus
                    ToolTip.text: "--poll N, --threads-http N, --metrics, --offline, --verbose, --no-cache-prompt"
                }
                ErrorNote { text: extra.error }
            }
        }
        Note { text: "API endpoint" }
        Input { id: endpoint; objectName: "endpoint"; error: page.issue("endpoint"); onTextChanged: page.choices=[] }
        ErrorNote { text: endpoint.error }
        Note { text: "Backend model ID" }
        Input { id: modelId; objectName: "modelId"; error: page.issue("model") }
        ErrorNote { text: modelId.error }
        Buttons {
            Action { text: "Discover models"; enabled: !endpoint.error; onClicked: api.act("discover",{value:endpoint.text.trim()}) }
            Action {
                objectName: "connect"; text: "Connect"; enabled: !endpoint.error && !page.rt.working && !page.rt.owned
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
    ColumnLayout {
        visible: page.tab==="contextManagement"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap

        Note { text: "Fallback context capacity" }
        Input { Layout.maximumWidth: 290*win.zoom; id: capacity; objectName: "capacity"; Layout.fillWidth: true; placeholderText: "Auto-detect"; validator: RegularExpressionValidator { regularExpression: /[0-9]+/ } }
        Note { text: "Context warnings (%)" }
        Input { Layout.maximumWidth: 290*win.zoom; id: warnings; objectName: "warnings"; Layout.fillWidth: true; placeholderText: "75,90,95"; validator: RegularExpressionValidator { regularExpression: /[0-9]{1,3}( *, *[0-9]{1,3}){0,2}/ } }
        ErrorNote { text: page.issue("contextManagement") }
    }
    ColumnLayout {
        visible: page.tab==="workspace"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
        Note { text: "Use Save access here to apply permission changes separately." }
        WorkspacePanel { id: access }
    }
    ColumnLayout {
        visible: page.tab==="diagnostics"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: win.t.gap
        Note { text: "Next launch" }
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
