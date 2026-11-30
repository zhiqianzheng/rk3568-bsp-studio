import QtQuick 2.15

Item {
    id: nav
    property Item surface
    property Item scope
    property int page: -1
    property color highlight
    property Item current
    property Item held
    property Item activeScope
    readonly property Item effectiveScope: enabled && scope ? modal(scope) : null
    property var history: []
    readonly property string title: current && current.visible && current.enabled ? current.remoteLabel || "" : ""
    readonly property bool currentUsable: !!current && current.visible && current.enabled

    onEffectiveScopeChanged: Qt.callLater(sync)
    onPageChanged: { release(true); current = null; activeScope = null; history = []; Qt.callLater(sync) }
    onEnabledChanged: { if (!enabled) release(true); Qt.callLater(sync) }
    Component.onDestruction: release(true)
    onCurrentChanged: if (!current && scope) Qt.callLater(sync)
    onCurrentUsableChanged: if (!currentUsable) { release(true); Qt.callLater(sync) }

    Rectangle {
        id: ring
        objectName: "remoteControlHighlight"
        parent: nav.current || nav
        anchors.fill: parent
        visible: !!nav.current && nav.enabled && !!nav.scope && nav.current.enabled
        z: 1000; radius: 6; color: "transparent"; border.width: 4; border.color: nav.highlight
    }

    function modal(node) {
        var children = node.children
        for (var i = children.length - 1; i >= 0; --i) {
            var child = children[i]
            if (!child.visible || !child.enabled || child === ring || child === nav) continue
            if (child.remoteModal) return modal(child)
            var inner = modal(child)
            if (inner !== child) return inner
        }
        return node
    }
    function collect(node, list, toolbar) {
        if (!node || !node.visible || !node.enabled || node === nav || node === ring) return
        toolbar = toolbar || node.remoteToolbar === true
        if (node.remoteLabel && node.width > 1 && node.height > 1) {
            var p = node.mapToItem(surface, 0, 0)
            list.push({item: node, x: p.x, y: p.y, w: node.width, h: node.height, toolbar: toolbar})
            return
        }
        for (var i = 0; i < node.children.length; ++i) collect(node.children[i], list, toolbar)
    }
    function sync() {
        var root = effectiveScope
        if (activeScope !== root) {
            if (held !== root) release(true)
            history = history.filter(function(v) { return v.root && v.item && v.root !== activeScope })
            if (activeScope && current) history.push({root: activeScope, item: current})
            activeScope = root
            var saved = history.find(function(v) { return v.root === root })
            current = saved ? saved.item : root && root.remoteLabel ? root : null
        }
        if (!root) { current = null; return [] }
        var list = []
        collect(root, list, false)
        if (!list.some(function(v) { return v.item === current })) {
            release(true)
            var sorted = list.slice().sort(function(a,b) {
                return Number(a.toolbar) - Number(b.toolbar) || a.y - b.y || a.x - b.x
            })
            current = sorted.length ? sorted[0].item : null
            if (current) reveal(current)
        }
        return list
    }
    function reveal(item) {
        for (var view = item.parent; view && view !== surface; view = view.parent) {
            if (typeof view.cancelFlick !== "function" || !view.contentItem) continue
            var p = item.mapToItem(view, 0, 0)
            view.cancelFlick()
            if (view.contentHeight > view.height) {
                var dy = p.y < 0 ? p.y : Math.max(0, p.y + item.height - view.height)
                view.contentY = Math.max(view.originY, Math.min(view.originY + view.contentHeight - view.height, view.contentY + dy))
            }
            if (view.contentWidth > view.width) {
                var dx = p.x < 0 ? p.x : Math.max(0, p.x + item.width - view.width)
                view.contentX = Math.max(view.originX, Math.min(view.originX + view.contentWidth - view.width, view.contentX + dx))
            }
        }
    }
    function moveInList(key) {
        for (var view = current.parent; view && view !== surface; view = view.parent) {
            if (typeof view.itemAtIndex !== "function" || typeof view.indexAt !== "function") continue
            var step = view.orientation === ListView.Horizontal ? ({"←":-1,"→":1})[key] : ({"↑":-1,"↓":1})[key]
            if (!step) continue
            var p = current.mapToItem(view.contentItem, current.width / 2, current.height / 2)
            var index = view.indexAt(p.x, p.y)
            if (index < 0) continue
            for (index += step; index >= 0 && index < view.count; index += step) {
                view.positionViewAtIndex(index, ListView.Contain); view.forceLayout()
                var targets = []
                collect(view.itemAtIndex(index), targets, false)
                if (targets.length) { current = targets[0].item; reveal(current); return true }
            }
        }
        return false
    }
    function move(key, list) {
        if (current.remoteScroll && (key === "↑" || key === "↓")) {
            var y = Math.max(current.originY, Math.min(current.originY + current.contentHeight - current.height,
                             current.contentY + (key === "↓" ? 1 : -1) * current.height * .72))
            if (Math.abs(y - current.contentY) > 1) { current.contentY = y; return }
        }
        if (moveInList(key)) return
        var a = list.find(function(v) { return v.item === current })
        if (!a) return
        var horizontal = key === "←" || key === "→"
        var sign = key === "←" || key === "↑" ? -1 : 1
        var best = null, distance = Infinity
        for (var i = 0; i < list.length; ++i) {
            var b = list[i]
            var dx = b.x + b.w / 2 - a.x - a.w / 2, dy = b.y + b.h / 2 - a.y - a.h / 2
            var forward = sign * (horizontal ? dx : dy), across = Math.abs(horizontal ? dy : dx)
            var gap = Math.max(0, across - (horizontal ? a.h + b.h : a.w + b.w) / 2)
            if (forward < 1 || gap > forward) continue
            var score = forward + across * .6 + gap * 4
            if (score < distance) { distance = score; best = b.item }
        }
        if (best) { current = best; reveal(best) }
    }
    function navigate(key) {
        var list = sync()
        if (activeScope && typeof activeScope.remoteKey === "function" && activeScope.remoteKey(key)) {
            if (typeof activeScope.remoteEnd === "function") held = activeScope
            return
        }
        if (!current) return
        if (key === "OK") {
            var target = current
            if (typeof target.remoteBegin === "function") { held = target; target.remoteBegin() }
            else if (typeof target.remoteActivate === "function") target.remoteActivate()
            else if (typeof target.tapped === "function") target.tapped()
            else if (target.inputMethodHints !== undefined) { target.forceActiveFocus(); Qt.inputMethod.show() }
        } else move(key, list)
    }
    function release(cancelled) {
        var target = held
        held = null
        if (target && typeof target.remoteEnd === "function") target.remoteEnd(cancelled)
    }
    function back() {
        sync()
        if (activeScope && typeof activeScope.remoteBack === "function") { activeScope.remoteBack(); return true }
        return false
    }
}
