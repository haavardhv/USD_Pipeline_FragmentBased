"""Properties, operators and panels. The sidebar (N) tab Mz lists every collection under Export with the
file it writes; the Collection properties tab shows one."""
import getpass
import os

import bpy
from bpy.props import CollectionProperty, EnumProperty, PointerProperty, StringProperty

from . import publish as pub

STATUS = [("placeholder", "Placeholder", ""), ("production_ready", "Production Ready", ""), ("locked", "Locked", "")]
ICON = {"error": "ERROR", "warning": "QUESTION", "info": "CHECKMARK", "ok": "CHECKMARK", "": "DOT"}


class MzMessage(bpy.types.PropertyGroup):
    level: StringProperty()
    text: StringProperty()
    collection: StringProperty()


class MzFragmentSettings(bpy.types.PropertyGroup):
    project_root: StringProperty(
        name="Project Root", default="$PROJECT",
        description="The project tree: the folder with fragment_types.json in it or above it. $PROJECT is read "
                    "from the environment")
    artist: StringProperty(name="Artist", default=getpass.getuser())
    comment: StringProperty(name="Comment")
    status: EnumProperty(name="Status", items=STATUS, default="placeholder")
    variant_set: StringProperty(
        name="Variant Set",
        description="The variant set of collections that name a variant, like damageVariant. A collection can "
                    "set its own")
    messages: CollectionProperty(type=MzMessage)
    state: StringProperty()        # "collection=level;..." from the last check or publish


def _state(settings):
    return dict(x.split("=", 1) for x in settings.state.split(";") if "=" in x)


def _record(settings, results, clear=True):
    if clear:
        settings.messages.clear()
    state = _state(settings)
    for name, (level, msgs) in results.items():
        state[name] = level
        for lvl, text in msgs:
            m = settings.messages.add()
            m.level, m.text, m.collection = lvl, text, name
    settings.state = ";".join(f"{k}={v}" for k, v in state.items())


def _level(msgs, ok=True):
    levels = [lvl for lvl, _ in msgs]
    return "error" if "error" in levels or not ok else "warning" if "warning" in levels else "ok"


class MZ_OT_check_fragments(bpy.types.Operator):
    bl_idname = "mz.check_fragments"
    bl_label = "Check"
    bl_description = "Check every collection under Export without writing anything"

    def execute(self, context):
        results = {}
        for job in pub.plan(context.scene):
            msgs = job.check(context.scene)
            results[job.col.name] = (_level(msgs), msgs)
        _record(context.scene.mz_fragment, results)
        return {"FINISHED"}


class MZ_OT_publish_fragments(bpy.types.Operator):
    bl_idname = "mz.publish_fragments"
    bl_label = "Publish"
    bl_description = ("Write each collection under Export as a geo fragment file, if it passes the checks. "
                      "With a collection given, only that one")

    collection: StringProperty()

    def execute(self, context):
        jobs = [j for j in pub.plan(context.scene) if not self.collection or j.col.name == self.collection]
        if not jobs:
            self.report({"ERROR"}, f"Nothing to publish: put collections in a collection named {pub.EXPORT}.")
            return {"CANCELLED"}
        results, done = {}, 0
        for job in jobs:
            ok, msgs = pub.publish(job, context.scene)
            results[job.col.name] = (_level(msgs, ok), msgs)
            done += ok
        _record(context.scene.mz_fragment, results)
        failed = len(jobs) - done
        self.report({"WARNING"} if failed else {"INFO"},
                    f"Published {done} of {len(jobs)}" + (f"; {failed} refused, see the Mz panel" if failed else ""))
        return {"FINISHED"}


class MZ_OT_open_fragment_folder(bpy.types.Operator):
    bl_idname = "mz.open_fragment_folder"
    bl_label = "Open Folder"
    bl_description = "Open the fragment's folder"

    collection: StringProperty()

    def execute(self, context):
        for job in pub.plan(context.scene):
            if job.col.name == self.collection and job.req:
                folder = job.req.folder()
                if os.path.isdir(folder):
                    bpy.ops.wm.path_open(filepath=folder)
                    return {"FINISHED"}
                self.report({"WARNING"}, f"{folder} doesn't exist yet: it's made on the first publish.")
        return {"CANCELLED"}


def _draw_row(layout, job, state):
    row = layout.row(align=True)
    row.label(text="", icon=ICON.get(state.get(job.col.name, ""), "DOT"))
    col = row.column(align=True)
    col.label(text=job.col.name)
    sub = col.row()
    sub.enabled = False
    sub.label(text=f"{job.file_name}   /Root/{job.prim}" if job.req else "not a file name")
    op = row.operator("mz.publish_fragments", text="", icon="EXPORT")
    op.collection = job.col.name


def _draw_messages(layout, settings, only=None):
    msgs = [m for m in settings.messages if only is None or m.collection == only]
    if not msgs:
        return
    box = layout.box()
    for m in msgs:
        row = box.row()
        row.label(text="", icon=ICON.get(m.level, "DOT"))
        col = row.column(align=True)
        col.scale_y = 0.8
        text = m.text if only else f"{m.collection}: {m.text}"
        for line in _wrap(text, 70):
            col.label(text=line)


def _wrap(text, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


class VIEW3D_PT_mz_fragments(bpy.types.Panel):
    bl_label = "Mz Fragments"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Mz"

    def draw(self, context):
        s = context.scene.mz_fragment
        layout = self.layout
        col = layout.column(align=True)
        col.prop(s, "project_root")
        col.prop(s, "variant_set")
        col = layout.column(align=True)
        col.prop(s, "artist")
        col.prop(s, "comment")
        col.prop(s, "status")
        jobs = pub.plan(context.scene)
        if pub.export_root() is None:
            layout.label(text=f"Make a collection named {pub.EXPORT}, and put", icon="INFO")
            layout.label(text="one collection in it per file.")
            return
        if not jobs:
            layout.label(text=f"{pub.EXPORT} has no collections in it.", icon="INFO")
            return
        box = layout.box()
        state = _state(s)
        for job in jobs:
            _draw_row(box, job, state)
        row = layout.row(align=True)
        row.operator("mz.check_fragments", icon="VIEWZOOM")
        row.operator("mz.publish_fragments", text="Publish All", icon="EXPORT").collection = ""
        _draw_messages(layout, s)


class COLLECTION_PT_mz_fragment(bpy.types.Panel):
    bl_label = "Mz Fragment"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "collection"

    @classmethod
    def poll(cls, context):
        root = pub.export_root()
        col = context.collection
        return root is not None and col is not None and col.name in root.children

    def draw(self, context):
        col = context.collection
        s = context.scene.mz_fragment
        job = next(j for j in pub.plan(context.scene) if j.col == col)
        layout = self.layout
        layout.label(text=job.file_name, icon="FILE")
        layout.prop(col, "mz_prim_name", text="Prim Name")
        layout.prop(col, "mz_variant_set", text="Variant Set")
        row = layout.row(align=True)
        row.operator("mz.publish_fragments", text="Publish", icon="EXPORT").collection = col.name
        row.operator("mz.open_fragment_folder", icon="FILE_FOLDER").collection = col.name
        _draw_messages(layout, s, only=col.name)


CLASSES = (MzMessage, MzFragmentSettings, MZ_OT_check_fragments, MZ_OT_publish_fragments,
           MZ_OT_open_fragment_folder, VIEW3D_PT_mz_fragments, COLLECTION_PT_mz_fragment)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.mz_fragment = PointerProperty(type=MzFragmentSettings)
    bpy.types.Collection.mz_prim_name = StringProperty(
        name="Prim Name", description="The prim this collection becomes under /Root. Empty: the fragment's "
                                      "name in PascalCase, the same for every variant and purpose")
    bpy.types.Collection.mz_variant_set = StringProperty(
        name="Variant Set", description="Empty: the Variant Set in the Mz Fragments panel")


def unregister():
    del bpy.types.Collection.mz_variant_set
    del bpy.types.Collection.mz_prim_name
    del bpy.types.Scene.mz_fragment
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
