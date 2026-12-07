
"""
/***************************************************************************
 Interactive North Point
                                 A QGIS plugin
 Interactive compass rotation tool
                              -------------------
        begin                : 2026-06-19
        copyright            : (C) 2026 by Alister Hood
        email                : alister.hood@gmail.com
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""


from qgis.PyQt.QtWidgets import QWidget, QFrame, QVBoxLayout, QToolButton, QMenu, QAction
from qgis.PyQt.QtCore import Qt, QEvent, QRectF, QObject, QSize, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QPainter, QIcon, QCursor, QPixmap, QColor, QPen
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.core import QgsProject
import math
import os

plugin_dir = os.path.dirname(__file__)
cursor_path = os.path.join(plugin_dir, "cursor.png")
icon_path = os.path.join(plugin_dir, "icon.svg")
svg_path = os.path.join(plugin_dir, "north-point.svg")
SNAP_OPTIONS = [1, 5.0, 10.0, 15.0, 22.5, 30.0, 45.0, 90.0]

try:
    QtLeftButton = Qt.MouseButton.LeftButton #QT6
    QtRightButton = Qt.MouseButton.RightButton
    context_menu = Qt.ContextMenuPolicy.CustomContextMenu
    hint = QPainter.RenderHint.Antialiasing
    resize_event = QEvent.Type.Resize
    CLOSED_HAND = Qt.CursorShape.ClosedHandCursor
    SHIFT_MOD = Qt.KeyboardModifier.ShiftModifier
except AttributeError:
    QtLeftButton = Qt.LeftButton #QT5
    QtRightButton = Qt.RightButton
    context_menu = Qt.CustomContextMenu
    hint = QPainter.Antialiasing
    resize_event = QEvent.Resize
    CLOSED_HAND = Qt.ClosedHandCursor
    SHIFT_MOD = Qt.ShiftModifier

class SvgCompassDial(QWidget):
    valueChanged = pyqtSignal(float)
    deltaChanged = pyqtSignal(float)
    interactionEnded = pyqtSignal()

    def __init__(self, canvas, iface, parent=None):
        super().__init__(parent)

        self.canvas = canvas
        self.value = 0.0   # ✅ float instead of int
        self.press_angle = None
        self.press_value = None
        self.iface = iface
        self._maptips_were_enabled = False
        self.hovered = False
        self.drag_cancelled = False
        self.drag_button = None

        # Pre-compile the SVG bytes once; QSvgRenderer reuses them on every
        # paintEvent without re-parsing.
        self._renderer = QSvgRenderer(svg_path)
        
        # Create a custom cursor for when we mouseover the north point
        pixmap = QPixmap(cursor_path)
        # hotspot = where the click point is within the image
        # AI says it would be better for HIDPI if we add this and provide a 64x64 icon as well
        #pixmap.setDevicePixelRatio(self.devicePixelRatioF())
        self.rotate_cursor = QCursor(pixmap, 15, 13)  # centre for 32x32

    # ------------------------------------------------------------- #
    # Painting
    # ------------------------------------------------------------- #

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(hint)

        w, h = self.width(), self.height()
        side = min(w, h)

        cx, cy = w / 2, h / 2

        if self.hovered:
            painter.save()
            painter.setRenderHint(hint)

            # soft white highlight and black outline
            painter.setBrush(QColor(255, 255, 255, 30))
            painter.setPen(QPen(QColor(0, 0, 0, 255), 1))
            painter.drawRect(QRectF(0,0,w,h))

            painter.restore()

        # ✅ draw shadow (only when dragging)
        if self.press_value is not None:
            painter.save()

            painter.translate(cx, cy)
            painter.rotate((-self.press_value) % 360)
            painter.translate(-side / 2, -side / 2)

            painter.setOpacity(0.3)  # subtle shadow
            self._renderer.render(painter, QRectF(0, 0, side, side))

            painter.restore()

        # ✅ draw live dial
        painter.translate(cx, cy)
        painter.rotate((-self.value) % 360)
        painter.translate(-side / 2, -side / 2)

        painter.setOpacity(1.0)
        self._renderer.render(painter, QRectF(0, 0, side, side))

        painter.end()

    # ------------------------------------------------------------- #
    # Mouse cursor events
    # ------------------------------------------------------------- #

    def enterEvent(self, event):
        # show our custom cursor and highlight the widget
        self.setCursor(self.rotate_cursor)
        self.hovered = True
        self.update()

        # make sure map tips are disabled
        action = self.iface.actionMapTips()

        # ✅ store current state properly
        self._maptips_were_enabled = action.isChecked()

        if self._maptips_were_enabled:
            action.trigger()   # toggle OFF

        event.accept()

    def leaveEvent(self, event):
        # restore default (important!)
        self.unsetCursor()
        self.hovered = False
        self.update()

        action = self.iface.actionMapTips()

        # ✅ restore only if we turned it off
        if self._maptips_were_enabled:
            action.trigger()

        self._maptips_were_enabled = None

        event.accept()

    # ------------------------------------------------------------- #
    # Input handling
    # ------------------------------------------------------------- #

    def mousePressEvent(self, event):
        if event.button() == QtRightButton:
            self.setValue(0.0)
            event.accept()
            if self.drag_button == QtLeftButton:
                self.drag_cancelled = True
                self.press_angle = None
                self.press_value = None
                self.deltaChanged.emit(0.0)
            return

        if event.button() == QtLeftButton:
            self.setCursor(CLOSED_HAND)  # grabbing
            self.drag_button = QtLeftButton
            self.drag_cancelled = False
            self.grabMouse()
            pos = event.pos()
            cx = self.width() / 2
            cy = self.height() / 2
            dx = pos.x() - cx
            dy = cy - pos.y()
            angle = math.degrees(math.atan2(dx, dy)) % 360
            # ✅ store click direction
            self.press_angle = angle
            # ✅ store current rotation (updates when we rotate)
            self.press_value = self.value
            event.accept()
            return

        event.ignore()

    def mouseMoveEvent(self, event):
        if self.drag_button == QtLeftButton and not self.drag_cancelled and event.buttons() & QtLeftButton:
            self._set_value_from_pos(event.pos(), event.modifiers())
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        if event.button() == QtRightButton:
            event.ignore()
            return

        if event.button() == QtLeftButton:
            self.setCursor(self.rotate_cursor)  # back to hover state
            self.press_angle = None
            self.press_value = None
            self.drag_cancelled = False
            self.drag_button = None
            self.releaseMouse()
            self.canvas.refresh() # actually re-render rather than just rotating the already rendered map
            self.interactionEnded.emit() # clear status bar message
            event.accept()
        else:
            event.ignore()

    # ------------------------------------------------------------- #
    # Value handling (float)
    # ------------------------------------------------------------- #

    def setValue(self, v):
        v = v % 360.0
        if abs(self.value - v) < 0.001:
            return

        self.value = v
        self.valueChanged.emit(self.value)
        self.update()

    def _set_value_from_pos(self, pos, modifiers):
        cx = self.width() / 2
        cy = self.height() / 2

        dx = pos.x() - cx
        dy = cy - pos.y()

        angle = math.degrees(math.atan2(dx, dy)) % 360

        # ✅ difference between where we clicked and where we are now
        delta = (angle - self.press_angle + 180) % 360 - 180

        if modifiers & SHIFT_MOD:
            snap = self.snap_increment
            delta = round(delta / snap) * snap

        # print rotation to status bar
        self.deltaChanged.emit(delta)

        # ✅ apply the rotation to original value
        value = (self.press_value - delta) % 360

        self.setValue(value)

class InteractiveNorthPlugin(QObject):  # Inherit QObject to support installEventFilter
    def __init__(self, iface):
        super().__init__()
        self.iface = iface
        self.canvas = self.iface.mapCanvas()
        self.snap_increment = 22.5  # default

        # References to our UI elements
        self.container = None
        self.dial = None
        self.status_button = None

    def initGui(self):
        """Called when QGIS initializes or the plugin is turned on."""
        # 1. Create the toggle button for the status bar

        self.status_button = QToolButton()
        self.status_button.setCheckable(True)
        self.status_button.setEnabled(False)
        self.status_button.setAutoRaise(True)  # toolbar-style

        # ✅ Load your SVG
        self.status_button.setIcon(QIcon(icon_path))

        self.status_button.setToolTip("Toggle the interactive north point / Right-click to select snapping mode increment")
        self.status_button.toggled.connect(self.toggle_widget)
        
        # Implement context menu to configure snapping mode snap increment
        self.status_button.setContextMenuPolicy(context_menu)
        self.status_button.customContextMenuRequested.connect(self.show_snap_menu)

        # 2. Inject button into QGIS Status Bar
        self.iface.statusBarIface().addPermanentWidget(self.status_button)

        # 3. Connect project state signals to manage button availability safely
        QgsProject.instance().readProject.connect(self.enable_plugin_ui)
        QgsProject.instance().layersAdded.connect(self.enable_plugin_ui)
        # cleared fires for both "New Project" and closing a project.
        # We defer the check so QGIS has time to finish setting up the new
        # empty project before we decide whether to enable or disable the button.
        QgsProject.instance().cleared.connect(self._on_project_cleared)

        # 4. If a project is already open when the plugin loads, enable immediately
        if QgsProject.instance().mapLayers():
            self.enable_plugin_ui()

    def unload(self):
        """CRITICAL: Completely unloads elements from memory when plugin is disabled/removed."""
        # 1. Disconnect any global project signals
        try:
            QgsProject.instance().readProject.disconnect(self.enable_plugin_ui)
        except TypeError:
            pass
        try:
            QgsProject.instance().layersAdded.disconnect(self.enable_plugin_ui)
        except TypeError:
            pass
        try:
            QgsProject.instance().cleared.disconnect(self._on_project_cleared)
        except TypeError:
            pass
        try:
            QgsProject.instance().cleared.disconnect(self.disable_plugin_ui)
        except TypeError:
            pass
        # 2. Tear down the map widget if it is actively running
        self.destroy_widget()

        # 3. Strip the button away from the QGIS status bar frame
        if self.status_button:
            self.iface.statusBarIface().removeWidget(self.status_button)
            self.status_button.deleteLater()
            self.status_button = None

    def _on_project_cleared(self):
        """Called when the project is cleared (new project or project closed).
        Disables the widget immediately, then defers a check: if QGIS created
        a new empty project the button stays disabled until a layer is added.
        """
        self.disable_plugin_ui()
        # A short defer lets QGIS finish any post-clear setup before we check.
        QTimer.singleShot(0, self._check_enable_after_clear)

    def _check_enable_after_clear(self):
        """Re-enables the button if a new project already has layers."""
        if QgsProject.instance().mapLayers():
            self.enable_plugin_ui()

    def enable_plugin_ui(self, *args):
        """Enables the toggle button once a project structure exists."""
        if self.status_button:
            self.status_button.setEnabled(True)

    def disable_plugin_ui(self):
        """Disables button and hides widget when dropping back to empty welcome screens."""
        if self.status_button:
            self.status_button.setChecked(False)
            self.status_button.setEnabled(False)
        self.destroy_widget()

    def toggle_widget(self, checked):
        """Handles turning the on-canvas widget display on or off."""
        if checked:
            self.build_widget()
        else:
            self.destroy_widget()

    def build_widget(self):
        """Instantiates and anchors our custom UI onto the active map frame."""
        # Guard: treat an externally-destroyed container as absent
        if self.container and self.container.isVisible():
            return

        """ AI suggests it would be safer to add this (if in future QGIS replaces the canvas object)"""
        # self.canvas = self.iface.mapCanvas()
        self.container = QFrame(self.canvas)

        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(0, 0, 0, 0)

        self.dial = SvgCompassDial(self.canvas, self.iface, self.container)
        self.dial.snap_increment = self.snap_increment
        self.dial.setToolTip("Rotate map / Right-click to reset to 0° / Hold shift to rotate by regular increment")
        self.dial.setFixedSize(100, 100)
        """ fails in QT6 build, but do we need it? """
        # self.dial.setAttribute(Qt.WA_TranslucentBackground)
        self.dial.setAutoFillBackground(False)

        # Initial value sync
        current_rotation = self.canvas.rotation()
        self.dial.setValue((-current_rotation) % 360.0)
        layout.addWidget(self.dial)

        # Link signals
        self.dial.valueChanged.connect(self.rotate_map)
        self.canvas.rotationChanged.connect(self.update_dial_from_canvas)
        self.dial.interactionEnded.connect(self.clear_status)
        self.dial.deltaChanged.connect(self.update_status_delta)

        # Use an event filter to respond to canvas resizes instead of
        # monkey-patching resizeEvent on the shared canvas instance.
        self.canvas.installEventFilter(self)

        # Show before positioning so Qt has finalised geometry
        self.container.adjustSize()
        self.container.show()
        self.position_widget()

    def destroy_widget(self):
        """Cleans up the floating panel elements without touching other core components."""
        if self.container:
            # Disconnect canvas signals first to prevent ghost update callbacks
            try:
                self.canvas.rotationChanged.disconnect(self.update_dial_from_canvas)
            except TypeError:
                pass

            # Remove the event filter we installed in build_widget
            self.canvas.removeEventFilter(self)

            self.container.hide()
            self.container.deleteLater()
            self.container = None
            self.dial = None

    def show_snap_menu(self, pos):
        menu = QMenu(self.status_button)

        info = QAction("Rotation increment for snap mode (enabled by holding shift)", menu)
        info.setEnabled(False)
        menu.addAction(info)

        menu.addSeparator()

        for angle in SNAP_OPTIONS:
            if angle == 1:
                label = "1° (snap map to nearest whole degree)"
            else:
                label = f"{angle}°"

            action = QAction(label, menu)
            action.setCheckable(True)
            action.setChecked(angle == self.snap_increment)

            action.triggered.connect(lambda checked, a=angle: self.set_snap_increment(a))
            menu.addAction(action)

        try:
            menu.exec(self.status_button.mapToGlobal(pos))   # Qt6
        except AttributeError:
            menu.exec_(self.status_button.mapToGlobal(pos))  # Qt5

    def set_snap_increment(self, value):
        self.snap_increment = value
        if self.dial:
            self.dial.snap_increment = value

    # ------------------------------------------------------------------ #
    # QObject event filter — handles canvas resize without monkey-patching #
    # ------------------------------------------------------------------ #

    def eventFilter(self, obj, event):
        """Intercept resize events on the map canvas to reposition our widget."""
        if obj is self.canvas and event.type() == resize_event:
            self.position_widget()
        return False  # Always let Qt continue normal event processing

    # ------------------------------------------------------------------ #
    # Rotation helpers                                                      #
    # ------------------------------------------------------------------ #

    def rotate_map(self, value):
        """Translates dial position to canvas rotation."""
        self.canvas.setRotation((-value) % 360)

    def update_dial_from_canvas(self):
        """Keeps the dial in sync when the canvas is rotated by other means."""
        if self.container and self.dial:
            self.dial.blockSignals(True)
            self.dial.setValue((-self.canvas.rotation()) % 360.0)
            self.dial.blockSignals(False)

    def position_widget(self):
        if self.container:
            self.container.move(
                self.canvas.width() - self.container.width() - 25, 25
            )
    
    def update_status_delta(self, delta):
        msg = f"Δ {delta:.1f}°"
        self.iface.statusBarIface().showMessage(msg)

    def clear_status(self):
        self.iface.statusBarIface().clearMessage()

def classFactory(iface):
    """QGIS entry point — called by QGIS when the plugin is loaded."""
    return InteractiveNorthPlugin(iface)