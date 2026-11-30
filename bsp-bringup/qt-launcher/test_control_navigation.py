"""Offscreen Qt regression for menu scope, geometry and long-press ownership."""
import os
from pathlib import Path
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
from PyQt5.QtCore import QObject, QUrl
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtQml import QQmlComponent, QQmlEngine


class ControlNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.engine = QQmlEngine()
        component = QQmlComponent(self.engine)
        component.setData(b'''import QtQuick 2.15
Item {
    id: scene; width: 600; height: 400
    property int activations: 0
    property bool down: false
    ControlNavigator { id: nav; objectName: "nav"; surface: scene; scope: scene; highlight: "gold" }
    Rectangle { x: 10; y: 30; width: 80; height: 40; property string remoteLabel: "First"
        RemoteHit { anchors.fill: parent; remoteLabel: "First"; onClicked: ++scene.activations }
        function remoteActivate() { children[0].remoteActivate() } }
    Rectangle { x: 110; y: 30; width: 80; height: 40; enabled: false; property string remoteLabel: "Disabled" }
    Rectangle { x: 210; y: 30; width: 80; height: 40; property string remoteLabel: "Open"
        function remoteActivate() { dialog.visible = true } }
    Rectangle { x: 210; y: 130; width: 90; height: 45; property string remoteLabel: "Hold"
        function remoteBegin() { scene.down = true } function remoteEnd(cancelled) { scene.down = false } }
    Rectangle { id: dialog; visible: false; width: 400; height: 300; readonly property bool remoteModal: true
        function remoteBack() { visible = false }
        RemoteHit { width: 80; height: 40; remoteLabel: "Dismiss"; onClicked: dialog.remoteBack() } }
}''', QUrl.fromLocalFile(str(Path(__file__).resolve().with_name('NavigationFixture.qml'))))
        self.scene = component.create()
        self.assertIsNotNone(self.scene, [e.toString() for e in component.errors()])
        self.nav = self.scene.findChild(QObject, 'nav')
        self.nav.sync()

    def test_modal_restore_and_disabled_target(self):
        self.nav.navigate('OK')
        self.assertEqual(self.scene.property('activations'), 1)
        self.nav.navigate('→')
        self.assertEqual(self.nav.property('title'), 'Open')
        self.nav.navigate('OK'); self.nav.sync()
        self.nav.navigate('↓')
        self.assertEqual(self.nav.property('title'), 'Dismiss')
        self.assertTrue(self.nav.back()); self.nav.sync()
        self.assertEqual(self.nav.property('title'), 'Open')

    def test_hold_is_released_on_scope_loss(self):
        self.nav.navigate('→'); self.nav.navigate('↓'); self.nav.navigate('OK')
        self.assertTrue(self.scene.property('down'))
        self.nav.setProperty('enabled', False)
        self.assertFalse(self.scene.property('down'))

    def test_scroll_across_virtual_list_skipping_disabled_rows(self):
        component = QQmlComponent(self.engine)
        component.setData(b'''import QtQuick 2.15
import QtQuick.Window 2.15
Window {
    width: 300; height: 100; visible: true
    Item { id: scene; anchors.fill: parent
        ControlNavigator { objectName: "listNav"; surface: scene; scope: scene; highlight: "gold" }
        ListView { objectName: "rows"; width: 200; height: 80; clip: true; model: 40; cacheBuffer: 0
            delegate: Rectangle { width: 200; height: 36; enabled: index !== 3
                property string remoteLabel: "row " + index }
        }
    }
}''', QUrl.fromLocalFile(str(Path(__file__).resolve().with_name('ListFixture.qml'))))
        window = component.create()
        self.assertIsNotNone(window, [e.toString() for e in component.errors()])
        self.addCleanup(window.close)
        self.app.processEvents()
        rows = window.findChild(QObject, 'rows')
        nav = window.findChild(QObject, 'listNav')
        rows.forceLayout()
        nav.sync()
        for _ in range(11):
            nav.navigate('↓')
            self.app.processEvents()
        self.assertEqual(nav.property('title'), 'row 12')
        self.assertGreater(rows.property('contentY'), 0)
        nav.navigate('↑')
        self.assertEqual(nav.property('title'), 'row 11')
