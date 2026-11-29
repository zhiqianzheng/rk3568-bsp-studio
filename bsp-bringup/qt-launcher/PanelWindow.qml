import QtQuick 2.15
import QtQuick.Window 2.15

Window {
    id: shell
    property bool inverted: false
    default property alias sceneData: surface.data

    // Keep the entire scene in one coordinate system, including overlays and keyboards.
    property Item displaySurface: Item {
        id: surface
        parent: shell.contentItem
        anchors.fill: parent
        rotation: shell.inverted ? 180 : 0
    }
}
