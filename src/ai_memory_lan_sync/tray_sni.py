from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


def load_icon_argb(path: Path, size: int = 64) -> tuple[int, int, bytes]:
    from PIL import Image

    img = Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    # StatusNotifierItem IconPixmap expects ARGB network byte order (big-endian)
    r, g, b, a = img.split()
    argb = Image.merge("RGBA", (a, r, g, b))
    return size, size, argb.tobytes()


class StatusNotifierTray:
    """Tray icon via freedesktop StatusNotifierItem (COSMIC/Pop!_OS)."""

    def __init__(
        self,
        *,
        icon_path: Path,
        tooltip: str,
        on_activate: Callable[[], None],
        on_sync: Callable[[], None],
        on_quit: Callable[[], None],
        status_text: Callable[[], str],
    ) -> None:
        self.icon_path = icon_path
        self.tooltip = tooltip
        self.on_activate = on_activate
        self.on_sync = on_sync
        self.on_quit = on_quit
        self.status_text = status_text
        self._bus = None
        self._item = None
        self._menu = None
        self._name = None

    def attach(self) -> bool:
        """Registra o tray no session bus (usa o GLib main loop já ativo)."""
        try:
            import dbus
            import dbus.mainloop.glib
            import dbus.service
        except Exception as exc:  # noqa: BLE001
            log.error("dependências do tray ausentes (python3-dbus/python3-gi): %s", exc)
            return False

        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        bus = dbus.SessionBus()
        self._bus = bus
        pid = os.getpid()
        bus_name = f"org.kde.StatusNotifierItem-{pid}-1"
        obj_path = "/StatusNotifierItem"
        menu_path = "/Menu"

        width, height, pixels = load_icon_argb(self.icon_path)
        icon_pixmap = [(width, height, dbus.ByteArray(pixels))]

        item_cls = _make_item_class(dbus)
        menu_cls = _make_menu_class(dbus)

        self._name = dbus.service.BusName(bus_name, bus)
        self._item = item_cls(
            bus,
            obj_path,
            icon_pixmap=icon_pixmap,
            tooltip_title=self.tooltip,
            tooltip_body=self.status_text(),
            menu_path=menu_path,
            on_activate=self.on_activate,
        )
        self._menu = menu_cls(
            bus,
            menu_path,
            on_open=self.on_activate,
            on_sync=self.on_sync,
            on_quit=self.on_quit,
            status_text=self.status_text,
        )

        try:
            watcher = bus.get_object(
                "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher"
            )
            iface = dbus.Interface(watcher, "org.kde.StatusNotifierWatcher")
            iface.RegisterStatusNotifierItem(bus_name)
            log.info("tray registrado em StatusNotifierWatcher (%s)", bus_name)
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "StatusNotifierWatcher indisponível (%s). "
                "O sync continua; ícone pode não aparecer até o desktop expor tray.",
                exc,
            )
        return True

    def update_tooltip(self, text: str) -> None:
        self.tooltip = text
        if self._item is not None:
            try:
                self._item.Title = text
                self._item.ToolTip = ("", [], self.tooltip, self.status_text())
                self._item.NewToolTip()
                self._item.NewTitle()
            except Exception:  # noqa: BLE001
                log.debug("tooltip update failed", exc_info=True)


def _make_item_class(dbus_mod):
    import dbus.service

    class StatusNotifierItem(dbus.service.Object):
        IFACE = "org.kde.StatusNotifierItem"

        def __init__(
            self,
            bus,
            path,
            *,
            icon_pixmap,
            tooltip_title,
            tooltip_body,
            menu_path,
            on_activate,
        ):
            super().__init__(bus, path)
            self._icon_pixmap = icon_pixmap
            self._tooltip_title = tooltip_title
            self._tooltip_body = tooltip_body
            self._menu_path = menu_path
            self._on_activate = on_activate
            self.Category = "ApplicationStatus"
            self.Id = "ai-memory-lan-sync"
            self.Title = tooltip_title
            self.Status = "Active"
            self.IconName = ""
            self.IconPixmap = icon_pixmap
            self.OverlayIconName = ""
            self.AttentionIconName = ""
            self.AttentionIconPixmap = []
            self.ToolTip = ("", [], tooltip_title, tooltip_body)
            self.ItemIsMenu = False
            self.Menu = dbus_mod.ObjectPath(menu_path)
            self.WindowId = 0

        @dbus.service.method(IFACE, in_signature="ii", out_signature="")
        def ContextMenu(self, _x, _y):
            return

        @dbus.service.method(IFACE, in_signature="ii", out_signature="")
        def Activate(self, _x, _y):
            log.info("StatusNotifierItem.Activate")
            self._on_activate()

        @dbus.service.method(IFACE, in_signature="ii", out_signature="")
        def SecondaryActivate(self, _x, _y):
            log.info("StatusNotifierItem.SecondaryActivate")
            self._on_activate()

        @dbus.service.method(IFACE, in_signature="is", out_signature="")
        def Scroll(self, _delta, _orientation):
            return

        @dbus.service.signal(IFACE, signature="")
        def NewTitle(self):
            pass

        @dbus.service.signal(IFACE, signature="")
        def NewIcon(self):
            pass

        @dbus.service.signal(IFACE, signature="")
        def NewAttentionIcon(self):
            pass

        @dbus.service.signal(IFACE, signature="")
        def NewOverlayIcon(self):
            pass

        @dbus.service.signal(IFACE, signature="")
        def NewToolTip(self):
            pass

        @dbus.service.signal(IFACE, signature="s")
        def NewStatus(self, _status):
            pass

        @dbus.service.method(
            dbus_mod.PROPERTIES_IFACE,
            in_signature="ss",
            out_signature="v",
        )
        def Get(self, interface, prop):
            if interface != self.IFACE:
                raise dbus_mod.exceptions.DBusException("Unknown interface")
            return getattr(self, prop)

        @dbus.service.method(
            dbus_mod.PROPERTIES_IFACE,
            in_signature="s",
            out_signature="a{sv}",
        )
        def GetAll(self, interface):
            if interface != self.IFACE:
                return {}
            return {
                "Category": self.Category,
                "Id": self.Id,
                "Title": self.Title,
                "Status": self.Status,
                "IconName": self.IconName,
                "IconPixmap": self.IconPixmap,
                "OverlayIconName": self.OverlayIconName,
                "AttentionIconName": self.AttentionIconName,
                "AttentionIconPixmap": self.AttentionIconPixmap,
                "ToolTip": self.ToolTip,
                "ItemIsMenu": self.ItemIsMenu,
                "Menu": self.Menu,
                "WindowId": self.WindowId,
            }

        @dbus.service.method(
            dbus_mod.PROPERTIES_IFACE,
            in_signature="ssv",
            out_signature="",
        )
        def Set(self, _interface, _prop, _value):
            return

        @dbus.service.signal(dbus_mod.PROPERTIES_IFACE, signature="sa{sv}as")
        def PropertiesChanged(self, _interface, _changed, _invalidated):
            pass

    return StatusNotifierItem


def _make_menu_class(dbus_mod):
    import dbus.service

    class DbusMenu(dbus.service.Object):
        IFACE = "com.canonical.dbusmenu"

        def __init__(self, bus, path, *, on_open, on_sync, on_quit, status_text):
            super().__init__(bus, path)
            self._on_open = on_open
            self._on_sync = on_sync
            self._on_quit = on_quit
            self._status_text = status_text
            self._revision = 1

        def _layout(self):
            status = self._status_text()
            root = (
                0,
                {"children-display": "submenu"},
                [
                    (1, {"label": f"Status: {status}", "enabled": False}, []),
                    (2, {"type": "separator"}, []),
                    (3, {"label": "Abrir painel"}, []),
                    (4, {"label": "Sincronizar agora"}, []),
                    (5, {"type": "separator"}, []),
                    (6, {"label": "Sair"}, []),
                ],
            )
            return self._revision, root

        @dbus.service.method(IFACE, in_signature="iias", out_signature="u(ia{sv}av)")
        def GetLayout(self, _parent_id, _recursion_depth, _property_names):
            return self._layout()

        @dbus.service.method(IFACE, in_signature="aias", out_signature="a(ia{sv})")
        def GetGroupProperties(self, ids, _property_names):
            layout = self._layout()[1]
            by_id = {0: layout[1]}
            for child in layout[2]:
                by_id[int(child[0])] = child[1]
            out = []
            for i in ids:
                props = by_id.get(int(i))
                if props is not None:
                    out.append((int(i), props))
            return out

        @dbus.service.method(IFACE, in_signature="is", out_signature="v")
        def GetProperty(self, id_, property_name):
            for item_id, props in self.GetGroupProperties([id_], []):
                if item_id == int(id_) and property_name in props:
                    return props[property_name]
            return ""

        @dbus.service.method(IFACE, in_signature="isvu", out_signature="")
        def Event(self, id_, event_id, _data, _timestamp):
            if str(event_id) != "clicked":
                return
            iid = int(id_)
            if iid == 3:
                self._on_open()
            elif iid == 4:
                self._on_sync()
            elif iid == 6:
                self._on_quit()

        @dbus.service.method(IFACE, in_signature="a(isvu)", out_signature="ai")
        def EventGroup(self, events):
            for ev in events:
                try:
                    self.Event(ev[0], ev[1], ev[2], ev[3])
                except Exception:  # noqa: BLE001
                    log.debug("EventGroup item failed", exc_info=True)
            return []

        @dbus.service.method(IFACE, in_signature="i", out_signature="b")
        def AboutToShow(self, _id):
            self._revision += 1
            self.LayoutUpdated(self._revision, 0)
            return True

        @dbus.service.method(IFACE, in_signature="ai", out_signature="aib")
        def AboutToShowGroup(self, ids):
            return [], False

        @dbus.service.signal(IFACE, signature="ui")
        def LayoutUpdated(self, revision, parent):
            pass

        @dbus.service.signal(IFACE, signature="a(ia{sv})a(ias)")
        def ItemsPropertiesUpdated(self, updated_props, removed_props):
            pass

        @dbus.service.method(
            dbus_mod.PROPERTIES_IFACE, in_signature="ss", out_signature="v"
        )
        def Get(self, interface, prop):
            if prop == "Version":
                return 3
            if prop == "Status":
                return "normal"
            if prop == "TextDirection":
                return "ltr"
            if prop == "IconThemePath":
                return []
            raise dbus_mod.exceptions.DBusException(f"unknown {prop}")

        @dbus.service.method(
            dbus_mod.PROPERTIES_IFACE, in_signature="s", out_signature="a{sv}"
        )
        def GetAll(self, _interface):
            return {
                "Version": 3,
                "Status": "normal",
                "TextDirection": "ltr",
                "IconThemePath": [],
            }

        @dbus.service.method(
            dbus_mod.PROPERTIES_IFACE, in_signature="ssv", out_signature=""
        )
        def Set(self, _interface, _prop, _value):
            return

    return DbusMenu
