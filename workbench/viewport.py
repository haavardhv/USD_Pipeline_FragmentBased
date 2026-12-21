"""The 3D viewport of the Scene view: usdview's own StageView, rendered with Storm.

It's for looking: dragging moves the camera, with no modifier key (left orbits, middle pans, right or the
wheel zooms; Alt combinations still work as in usdview). Ctrl+click picks a prim. One purpose is shown
at a time: proxy, render or guide.

The layout follows Blender's 3D viewport: a header with menus on the left (View, the camera, the purpose)
and icon groups on the right (Overlays, and Shading: wireframe, solid, material, each with a dropdown),
and round navigation buttons over the view's top right corner (drag to zoom, drag to pan, perspective or
orthographic, frame all). Under the view, the timeline plays, scrubs and steps through a stage with a frame
range (timeline.py); it shows the keys of the picked prim, or of the camera looked through.

Navigation works like Blender's Auto Depth and Zoom to Mouse Position: orbiting turns around the surface
under the pointer, zooming moves towards it, and panning keeps it under the pointer. Over empty space
it falls back to the camera's own centre. The clipping planes follow the scene's size, so a 2 cm object
can be looked at as closely as a set.

A click on empty space picks nothing. A picked point instance is that one instance: its box, untinted (Storm
can't tint one instance alone), not every copy of its prototype. The highlight is a soft tint, and the box shows only around what's picked.
A floor grid without end lies under it: one-unit cells, whatever the stage (Overlays).

It needs OpenUSD with imaging and usdview (setup_viewport.bat installs it from conda-forge). With
usd-core from pip there is no imaging; available() says so and the Scene view shows that instead.
"""
import math

from PySide6.QtCore import QEvent, QPoint, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QMenu, QToolButton, QVBoxLayout, QWidget

import theme
from bounds import tight_bound
from light_guides import find_lights, light_lines
from timeline import Timeline

FREE_FOV = 60.0         # the free camera's vertical field of view, in degrees (usdview's default)
PURPOSES = ("proxy", "render", "guide")
# What a Ctrl+click in the view picks: the prim hit, or the nearest prim above it of a kind (Kind.Registry.IsA,
# so Group also takes an assembly).
PICK_LEVELS = (("prim", "Prim", ""), ("subcomponent", "Subcomponent", "subcomponent"),
               ("component", "Component", "component"), ("group", "Group", "group"),
               ("assembly", "Assembly", "assembly"))


def pick_target(stage, path, top_path=None, kind=""):
    """The prim a click on path selects: path itself, or with kind, its nearest ancestor (or itself) of that kind.
    A hit inside a native instance's prototype selects the instance (top_path), the nearest prim the stage has.
    Nothing of that kind above it: the prim hit."""
    from pxr import Kind, Usd
    if stage is None or not path or path.isEmpty:
        return ""
    prim = stage.GetPrimAtPath(path)
    if (not prim or prim.IsInPrototype()) and top_path is not None and not top_path.isEmpty:
        prim = stage.GetPrimAtPath(top_path)
    if not prim:
        return str(path)
    if kind:
        p = prim
        while p and not p.IsPseudoRoot():
            k = Usd.ModelAPI(p).GetKind()
            if k and Kind.Registry.IsA(k, kind):
                return str(p.GetPath())
            p = p.GetParent()
    return str(prim.GetPath())


def point_instance(stage, target, top_path, top_index):
    """(target, instancer, index) when target lies inside the point instancer top_path's prototypes, the
    instance clicked being top_index; else None (the instancer itself or above it: all of it)."""
    from pxr import Sdf, UsdGeom
    if stage is None or not target or top_path is None or top_path.isEmpty or top_index is None or top_index < 0:
        return None
    inst = stage.GetPrimAtPath(top_path)
    t = Sdf.Path(target)
    if not inst or not inst.IsA(UsdGeom.PointInstancer) or t == top_path or not t.HasPrefix(top_path):
        return None
    return target, str(top_path), int(top_index)


_nav_class = None


def _rotation(m):
    from pxr import Gf
    r = Gf.Matrix4d(m)
    r.SetTranslateOnly(Gf.Vec3d(0))
    return r


def nav_stage_view():
    """usdview's StageView, with the camera on plain drags, picking on Ctrl+click, and navigation about
    the point under the pointer (see the module's docstring)."""
    global _nav_class
    if _nav_class is None:
        from pxr import Gf, Sdf, UsdGeom
        from pxr.Usdviewq.stageView import StageView

        class NavStageView(StageView):
            around_pointer = True         # Auto Depth and Zoom to Mouse Position; off: usdview's own
            drawn = Signal()              # after every frame drawn: the timeline's playback readout counts them
            emptyClicked = Signal()       # a click (no drag) on empty space
            instance_pick = None          # (prim path, instancer path, index): the one point instance picked
            show_grid = True
            show_cameras = show_lights = True
            lights = ()                   # the stage's light prims (find_lights)
            _light_guides = None          # the frame's guides, once worked out: [(prim path, world points)]

            def paintGL(self):
                self._light_guides = None     # the stage may have changed since the last frame drawn
                super().paintGL()
                self.drawn.emit()

            # ---------------------------------------------------------- bounds
            def _tight(self, prims, fallback):
                m = self._dataModel
                try:
                    r = tight_bound(prims, m.includedPurposes, m.currentFrame)
                except Exception:
                    r = None
                if r is None:
                    return fallback()
                return Gf.BBox3d(r) if not r.IsEmpty() else Gf.BBox3d()

            def getStageBBox(self):
                """The box drawn and framed: tight around what's drawn (see tight_bound)."""
                m = self._dataModel
                if not m.stage:
                    return StageView.getStageBBox(self)
                bbox = self._tight([m.stage.GetPseudoRoot()], lambda: StageView.getStageBBox(self))
                if bbox.GetRange().IsEmpty() or self._isInfiniteBBox(bbox):
                    bbox = self._getEmptyBBox()
                return bbox

            def _primSelectionChanged(self):
                """usdview recomputes the selection's box only in updateView, so a new selection kept the old
                box until the camera moved. Recompute it here, without the whole stage's."""
                super()._primSelectionChanged()
                try:
                    sel = self._dataModel.selection.getLCDPrims()
                    if len(sel) == 1 and sel[0].GetPath() == Sdf.Path.absoluteRootPath:
                        self._selectionBBox = self._bbox if not self._bbox.GetRange().IsEmpty() else \
                            self._getDefaultBBox()
                    else:
                        self._selectionBBox = self.getSelectionBBox()
                    self._selectionBrange = self._selectionBBox.ComputeAlignedRange()
                except Exception:
                    pass
                self.update()

            def resolveCamera(self):
                """usdview's, with the clipping planes worked out from the scene's box grown to take in the
                camera and light guides: from the geometry alone, the far plane cut them off before any geometry."""
                keep = self._bbox
                try:
                    self._bbox = self._clip_bbox(keep)
                    return StageView.resolveCamera(self)
                finally:
                    self._bbox = keep

            def _clip_bbox(self, bbox):
                m = self._dataModel
                cameras = self.camerasWithGuides if self.show_cameras else None
                if not m.viewSettings.displayCameraOracles or not (cameras or self.light_guides()):
                    return bbox
                r = Gf.Range3d(bbox.ComputeAlignedRange())
                for _path, pts in self.light_guides():
                    for p in pts:
                        r.UnionWith(p)
                pad = Gf.Vec3d(self.camera_guide_size * 3)
                for cam in cameras or []:
                    try:
                        if not cam or not cam.IsActive() or cam == m.viewSettings.cameraPrim:
                            continue
                        p = UsdGeom.Xformable(cam).ComputeLocalToWorldTransform(m.currentFrame).ExtractTranslation()
                    except Exception:
                        continue
                    r.UnionWith(p - pad)
                    r.UnionWith(p + pad)
                return Gf.BBox3d(r)

            def getSelectionBBox(self):
                prims = [n for n in self._dataModel.selection.getLCDPrims()
                         if n.IsActive() and not n.IsInPrototype()]
                box = self._instance_box(prims)
                return box if box is not None else self._tight(prims, lambda: StageView.getSelectionBBox(self))

            def _instance_box(self, prims):
                """The box of the one point instance picked: its prototype's box, moved by that instance's
                transform. None when the selection isn't that instance."""
                ip = self.instance_pick
                if not ip or len(prims) != 1 or str(prims[0].GetPath()) != ip[0]:
                    return None
                m = self._dataModel
                try:
                    inst = UsdGeom.PointInstancer(m.stage.GetPrimAtPath(ip[1]))
                    t = m.currentFrame
                    xforms = inst.ComputeInstanceTransformsAtTime(t, t, UsdGeom.PointInstancer.ExcludeProtoXform)
                    r = tight_bound(prims, m.includedPurposes, t)
                    if not inst or ip[2] >= len(xforms) or r is None or r.IsEmpty():
                        return None
                    world = UsdGeom.XformCache(t).GetLocalToWorldTransform(inst.GetPrim())
                    return Gf.BBox3d(Gf.BBox3d(r, world.GetInverse() * Gf.Matrix4d(xforms[ip[2]]) * world)
                                     .ComputeAlignedRange())
                except Exception:
                    return None

            def _processSelection(self):
                """usdview's, but a picked point instance isn't tinted: Storm's scene-index renderer (the
                only one left in OpenUSD 26) ignores the instance index and would tint every copy of the
                prototype. Its box alone shows it."""
                ip = self.instance_pick
                m = self._dataModel
                try:
                    picked = [str(p) for p in m.selection.getPrimPaths()]
                except Exception:
                    picked = []
                if not ip or not self._rendererSelectionNeedsUpdate or picked != [ip[0]]:
                    return super()._processSelection()
                self._rendererSelectionNeedsUpdate = False
                renderer = self._getRenderer()
                if not renderer:
                    return
                try:
                    renderer.ClearSelected()
                except Exception:
                    pass
                finally:
                    renderer = None

            def _processBBoxes(self):
                """usdview's, but a box only around what's picked: nothing picked (the pseudo-root), no box."""
                super()._processBBoxes()
                try:
                    paths = [p for p in self._dataModel.selection.getPrimPaths() if p != Sdf.Path.absoluteRootPath]
                except Exception:
                    paths = []
                self.boxed = bool(paths)
                if not paths:
                    self._renderParams.bboxes = []

            # ---------------------------------------------------------- points under the pointer
            def hit_at(self, x, y):
                """The world point drawn at window pixel (x, y), or None over empty space."""
                try:
                    inside, frustum = self.computePickFrustum(x, y)
                    hits = self.pick(frustum) if inside else []
                except Exception:
                    return None
                return Gf.Vec3d(hits[0].hitPoint) if hits else None

            def ray_point(self, x, y, depth):
                """The point on the ray through pixel (x, y), depth along the view direction."""
                cam = self._dataModel.viewSettings.freeCamera
                cam._pushToCameraTransform()
                frustum = cam._camera.frustum
                vx, vy, vw, vh = self.computeWindowViewport()
                ndc = Gf.Vec2d((x - vx) / vw * 2 - 1, 1 - (y - vy) / vh * 2)
                d = frustum.ComputePickRay(ndc).direction.GetNormalized()
                along = Gf.Dot(d, frustum.ComputeViewDirection()) or 1.0
                return frustum.position + d * (depth / along)

            def target_at(self, x, y):
                """What to navigate about: the surface under the pointer, else the camera's centre (for
                zoom: the point under the pointer at the centre's depth)."""
                cam = self._dataModel.viewSettings.freeCamera
                if not self.around_pointer or cam is None or cam.orthographic:
                    return None
                return self.hit_at(x, y)

            def _depth(self, point):
                cam = self._dataModel.viewSettings.freeCamera
                cam._pushToCameraTransform()
                f = cam._camera.frustum
                return Gf.Dot(point - f.position, f.ComputeViewDirection())

            # ---------------------------------------------------------- moves
            def orbit_about(self, pivot, d_theta, d_phi):
                """Tumble, turning about pivot instead of the camera's centre: the pivot stays put on screen."""
                cam = self._dataModel.viewSettings.freeCamera
                cam._pushToCameraTransform()
                r0 = _rotation(cam._camera.transform)
                cam.Tumble(d_theta, d_phi)
                if pivot is None:
                    return
                cam._pushToCameraTransform()
                w = r0.GetInverse() * _rotation(cam._camera.transform)     # the turn, in world space
                d = pivot - cam.center
                cam.center = cam.center + d - w.TransformDir(d)

            def zoom_about(self, target, scale):
                """Dolly by scale (below 1: closer), towards target if there is one."""
                cam = self._dataModel.viewSettings.freeCamera
                if target is None or cam.orthographic:
                    if cam.orthographic:
                        cam.fov *= scale
                    else:
                        cam.AdjustDistance(scale)
                    return
                cam.center = target + (cam.center - target) * scale
                cam.dist = cam.dist * scale

            def _settle_clipping(self, point=None):
                """Tell the camera how close the nearest thing is, so the near plane is as far out as it
                can be without clipping it."""
                cam = self._dataModel.viewSettings.freeCamera
                if cam is None or not self._dataModel.viewSettings.autoComputeClippingPlanes:
                    return
                try:
                    self.computeAndSetClosestDistance()
                except Exception:
                    pass

            def switchToFreeCamera(self, computeAndSetClosestDistance=True):
                """usdview's, which starts the free camera where the scene camera is, but with the free camera's
                own field of view, not the scene camera's lens. An orthographic one keeps its height."""
                vs = self._dataModel.viewSettings
                leaving = vs.cameraPrim is not None
                super().switchToFreeCamera(False)
                if not leaving:
                    return
                if not vs.freeCamera.orthographic:
                    vs.freeCamera.fov = FREE_FOV
                if computeAndSetClosestDistance:
                    self.computeAndSetClosestDistance()

            # ---------------------------------------------------------- events
            def mousePressEvent(self, event):
                mods = event.modifiers()
                if mods & (Qt.AltModifier | Qt.MetaModifier) or \
                        (mods & Qt.ControlModifier and event.button() == Qt.LeftButton):
                    return super().mousePressEvent(event)      # usdview's own: Alt to navigate, else pick
                self._dragActive = True
                r = self.devicePixelRatioF()
                x, y = event.position().x() * r, event.position().y() * r
                b = event.button()
                self._click = (x, y) if (b == Qt.LeftButton and not mods) else None
                if b == Qt.LeftButton:
                    mode = "truck" if mods & Qt.ShiftModifier else "tumble"
                elif b == Qt.MiddleButton:
                    mode = "truck"
                elif b == Qt.RightButton:
                    mode = "zoom"
                else:
                    mode = "none"
                self._cameraMode = mode
                self._lastX, self._lastY = x, y
                self._pivot = None
                # through a scene camera, only a drag leaves it: a click just gives the viewport the focus
                self._held = mode != "none" and self._dataModel.viewSettings.cameraPrim is not None
                if mode != "none" and not self._held:
                    self._start_move(x, y, mode)

            def _start_move(self, x, y, mode):
                """Navigate from pixel (x, y), with the free camera."""
                self._held = False
                self.switchToFreeCamera()
                self._pivot = self.target_at(x, y)
                if mode == "zoom" and self._pivot is None and self.around_pointer:
                    cam = self._dataModel.viewSettings.freeCamera
                    self._pivot = None if cam.orthographic else self.ray_point(x, y, cam.dist)

            def mouseMoveEvent(self, event):
                if not (self._dragActive and self._cameraMode in ("tumble", "zoom", "truck")):
                    return super().mouseMoveEvent(event)
                r = self.devicePixelRatioF()
                x, y = event.position().x() * r, event.position().y() * r
                dx, dy = x - self._lastX, y - self._lastY
                if dx == 0 and dy == 0:
                    return
                if getattr(self, "_held", False):
                    if abs(dx) + abs(dy) <= 4:
                        return
                    self._start_move(self._lastX, self._lastY, self._cameraMode)
                click = getattr(self, "_click", None)
                if click and abs(x - click[0]) + abs(y - click[1]) > 4:
                    self._click = None                     # a drag, not a click
                cam = self._dataModel.viewSettings.freeCamera
                pivot = getattr(self, "_pivot", None)
                if self._cameraMode == "tumble":
                    self.orbit_about(pivot, 0.25 * dx, 0.25 * dy)
                elif self._cameraMode == "zoom":
                    self.zoom_about(pivot, 1 + -.002 * (dx + dy))
                else:
                    per_pixel = cam.ComputePixelsToWorldFactor(float(self.GetPhysicalWindowSize()[1]))
                    if pivot is not None and cam.dist > 0:
                        per_pixel *= max(self._depth(pivot), 1e-9) / cam.dist   # the grabbed point follows
                    cam.Truck(-dx * per_pixel, dy * per_pixel)
                self._lastX, self._lastY = x, y
                self.updateGL()
                self.signalMouseDrag.emit()

            def mouseReleaseEvent(self, event):
                was = self._cameraMode
                click, self._click = getattr(self, "_click", None), None
                super().mouseReleaseEvent(event)
                if click is not None and event.button() == Qt.LeftButton:
                    if self.hit_at(*click) is None:
                        self.emptyClicked.emit()
                    return
                if was in ("tumble", "zoom", "truck"):
                    self._settle_clipping()

            def wheelEvent(self, event):
                self.switchToFreeCamera()
                r = self.devicePixelRatioF()
                x, y = event.position().x() * r, event.position().y() * r
                cam = self._dataModel.viewSettings.freeCamera
                target = self.target_at(x, y)
                if target is None and self.around_pointer and not cam.orthographic:
                    target = self.ray_point(x, y, cam.dist)
                self.zoom_about(target, 1 - max(-0.5, min(0.5, event.angleDelta().y() / 1000.)))
                self.updateGL()
                self._settle_clipping()

            def computeAndSetClosestDistance(self):
                """usdview's, once there is an OpenGL context to pick with; before the first paint it waits."""
                ctx = self.context()
                if ctx is None or not ctx.isValid():
                    self._closest_pending = True
                    return
                self._closest_pending = False
                super().computeAndSetClosestDistance()

            def initializeGL(self):
                super().initializeGL()
                if getattr(self, "_closest_pending", False):
                    QTimer.singleShot(0, self.computeAndSetClosestDistance)

            # ---------------------------------------------------------- camera and light guides
            camera_guide_size = 1.0       # the long side of a guide's film rectangle, in scene units

            def light_guides(self):
                """[(prim path, world points)] of the lights drawn at the current frame."""
                if not self.show_lights:
                    return []
                if self._light_guides is None:
                    self._light_guides = []
                    for light in self.lights:
                        try:
                            pts = light_lines(light, self._dataModel.currentFrame, self.camera_guide_size)
                            if pts:
                                self._light_guides.append((str(light.GetPath()), pts))
                        except Exception:
                            continue              # one odd light: the others still draw
                return self._light_guides

            def DrawCameraGuides(self, mvpMatrix):
                """The scene's cameras and lights, as lines; picked ones are blue. usdview calls this for its
                camera guides, when displayCameraOracles is on."""
                picked = {str(p) for p in self._dataModel.selection.getPrimPaths()}
                plain, lit = self._camera_lines(picked) if self.show_cameras else ([], [])
                lights = []
                for path, pts in self.light_guides():
                    (lit if path in picked else lights).extend(pts)
                self._draw_lines(mvpMatrix, ((plain, CAMERA_COLOUR), (lights, LIGHT_COLOUR), (lit, PICKED_COLOUR)))

            def _camera_lines(self, picked):
                """Each scene camera as Houdini draws it: lines from the camera to a film rectangle and a
                triangle on its top edge for up, at the current frame. usdview's own draws the whole clipping
                range, which for a USD camera reaches a million units. The camera looked through, inactive and
                invisible cameras aren't drawn. Returns (lines, lines of the picked ones)."""
                m = self._dataModel
                plain, lit = [], []
                d = self.camera_guide_size
                for cam in self.camerasWithGuides or []:
                    try:
                        if not cam or not cam.IsActive() or cam == m.viewSettings.cameraPrim:
                            continue
                        if UsdGeom.Imageable(cam).ComputeVisibility(m.currentFrame) == UsdGeom.Tokens.invisible:
                            continue
                        f = UsdGeom.Camera(cam).GetCamera(m.currentFrame).frustum
                    except Exception:
                        continue
                    persp = f.GetProjectionType() == Gf.Frustum.Perspective
                    if persp:                          # the film's long side is d, whatever the lens
                        w = f.GetWindow().GetSize()
                        depth = min(d / max(w[0], w[1], 1e-6), d * 3)
                        f.SetNearFar(Gf.Range1d(depth, depth * 2))
                    else:
                        f.SetNearFar(Gf.Range1d(0.0, d * 0.5))
                    c = list(f.ComputeCorners())       # 0 left bottom near, 1 right bottom, 2 left top, 3 right top
                    rect = (0, 1, 1, 3, 3, 2, 2, 0)
                    pts = [c[i] for i in rect]
                    if persp:
                        apex = f.position
                        for i in (0, 1, 2, 3):
                            pts += [apex, c[i]]
                    else:                              # orthographic: a box from the camera to the film
                        pts += [c[i + 4] for i in rect] + [p for i in (0, 1, 2, 3) for p in (c[i], c[i + 4])]
                    film = (0, 1, 2, 3) if persp else (4, 5, 6, 7)
                    lb, rb, lt, rt = (c[i] for i in film)
                    up = lt - lb
                    a, b = lt + (rt - lt) * 0.25, lt + (rt - lt) * 0.75
                    tip = lt + (rt - lt) * 0.5 + up * 0.3
                    pts += [a, b, b, tip, tip, a]
                    (lit if str(cam.GetPath()) in picked else plain).extend(pts)
                return plain, lit

            def _draw_lines(self, mvpMatrix, batches):
                """Draw batches of (world points, colour), two points a line."""
                import ctypes
                from OpenGL import GL
                points = [p for pts, _colour in batches for p in pts]
                if not points:
                    return
                prog = self.GetSimpleGLSLProgram()
                if prog.program == 0:
                    return
                if prog.useVAO:
                    if self._vao == 0:
                        self._vao = GL.glGenVertexArrays(1)
                    GL.glBindVertexArray(self._vao)
                if self._cameraGuidesVBO is None:
                    self._cameraGuidesVBO = GL.glGenBuffers(1)
                data = [x for p in points for x in (p[0], p[1], p[2])]
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._cameraGuidesVBO)
                GL.glBufferData(GL.GL_ARRAY_BUFFER, len(data) * 4, (ctypes.c_float * len(data))(*data),
                                GL.GL_DYNAMIC_DRAW)
                GL.glEnableVertexAttribArray(0)
                GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, False, 0, ctypes.c_void_p(0))
                GL.glUseProgram(prog.program)
                GL.glUniformMatrix4fv(prog.uniformLocations["mvpMatrix"], 1, GL.GL_TRUE,
                                      (ctypes.c_float * 16).from_buffer_copy(mvpMatrix))
                first = 0
                for pts, colour in batches:
                    if pts:
                        GL.glUniform4f(prog.uniformLocations["color"], *colour)
                        GL.glDrawArrays(GL.GL_LINES, first, len(pts))
                        first += len(pts)
                GL.glDisableVertexAttribArray(0)
                GL.glUseProgram(0)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                if prog.useVAO:
                    GL.glBindVertexArray(0)

            show_axes = True

            def DrawAxis(self, viewProjectionMatrix):
                if self.show_grid:
                    try:
                        self._draw_grid(viewProjectionMatrix)
                    except Exception:
                        pass
                if self.show_axes:
                    super().DrawAxis(viewProjectionMatrix)

            def _grid_program(self):
                if getattr(self, "_grid_prog", None) is None:
                    from pxr.Usdviewq.stageView import GLSLProgram
                    self._grid_prog = GLSLProgram(GRID_VS, GRID_FS, GRID_VS, GRID_FS, ["mvpMatrix", "eye", "colour"])
                return self._grid_prog

            def _draw_grid(self, mvpMatrix):
                """Houdini's floor grid, without end: a plane under the camera, its lines worked out per pixel
                in a shader (GRID_FS). Cells are one unit, every tenth line brighter; tenths and hundreds fade
                in and out with the zoom, never with the stage. The axes through the origin are tinted.
                Drawn against the scene's depth, so what stands on it hides it, and with depth clamping, so the
                far plane, which follows the scene's size, doesn't cut it off."""
                import ctypes
                from OpenGL import GL
                prog = self._grid_program()
                if prog.program == 0:
                    return
                cam = self._dataModel.viewSettings.freeCamera
                gfc, _ = self.resolveCamera()
                eye = gfc.frustum.position
                zup = self._stageIsZup
                height = abs(eye[2] if zup else eye[1])
                h = max(100.0, height * 2000.0)          # far enough that the horizon fades it out first
                cx, cy = (eye[0], eye[1]) if zup else (eye[0], eye[2])
                corners = [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy - h), (cx + h, cy + h),
                           (cx - h, cy + h)]
                data = [v for a, b in corners for v in ((a, b, 0.0) if zup else (a, 0.0, b))]
                if prog.useVAO:
                    if self._vao == 0:
                        self._vao = GL.glGenVertexArrays(1)
                    GL.glBindVertexArray(self._vao)
                if getattr(self, "_grid_vbo", None) is None:
                    self._grid_vbo = GL.glGenBuffers(1)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._grid_vbo)
                GL.glBufferData(GL.GL_ARRAY_BUFFER, len(data) * 4, (ctypes.c_float * len(data))(*data),
                                GL.GL_DYNAMIC_DRAW)
                GL.glEnableVertexAttribArray(0)
                GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, False, 0, ctypes.c_void_p(0))
                GL.glUseProgram(prog.program)
                GL.glUniformMatrix4fv(prog.uniformLocations["mvpMatrix"], 1, GL.GL_TRUE,
                                      (ctypes.c_float * 16).from_buffer_copy(mvpMatrix))
                GL.glUniform4f(prog.uniformLocations["eye"], eye[0], eye[1], eye[2], 1.0 if zup else 0.0)
                GL.glUniform4f(prog.uniformLocations["colour"], *GRID_COLOUR)
                state = {k: GL.glIsEnabled(k) for k in (GL.GL_DEPTH_TEST, GL.GL_BLEND, GL.GL_DEPTH_CLAMP,
                                                        GL.GL_CULL_FACE)}
                GL.glEnable(GL.GL_DEPTH_TEST)
                GL.glDepthFunc(GL.GL_LEQUAL)
                GL.glDepthMask(GL.GL_FALSE)
                GL.glEnable(GL.GL_DEPTH_CLAMP)
                GL.glDisable(GL.GL_CULL_FACE)
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, 6)
                GL.glDepthMask(GL.GL_TRUE)
                for k, on in state.items():
                    (GL.glEnable if on else GL.glDisable)(k)
                GL.glDisableVertexAttribArray(0)
                GL.glUseProgram(0)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                if prog.useVAO:
                    GL.glBindVertexArray(0)

            def fit_clipping_to(self, size):
                """Scale the free camera's fallback near plane to the scene, so framing a small object
                puts the camera close to it. usdview's default is 1 unit (here, a metre)."""
                from pxr.Usdviewq.freeCamera import FreeCamera
                FreeCamera.defaultNear = max(1e-5, min(1.0, size / 100.0)) if size > 0 else 1.0
        _nav_class = NavStageView
    return _nav_class

# The guides' lines
CAMERA_COLOUR = (0.85, 0.85, 0.87, 1)
LIGHT_COLOUR = (0.95, 0.78, 0.3, 1)
PICKED_COLOUR = (0.04, 0.52, 1.0, 1)
# The floor grid's lines: linear colour and alpha (the axes take their own tint in GRID_FS)
GRID_COLOUR = (0.55, 0.55, 0.55, 0.38)
GRID_VS = """#version 140
uniform mat4 mvpMatrix;
in vec3 position;
out vec3 world;
void main() { world = position; gl_Position = vec4(position, 1) * mvpMatrix; }"""
# Lines a pixel wide at every level (0.1, 1, 10, 100 units), each level fading out as its cells shrink
# under a few pixels, so the grid never turns to noise; the 10 and 100 lines add up and read brighter. The X
# axis is red, the other floor axis blue, as in Houdini. Near the horizon the plane fades away.
GRID_FS = """#version 140
in vec3 world;
out vec4 outColor;
uniform vec4 eye;
uniform vec4 colour;
float line(vec2 p, float cell, vec2 px) {
    vec2 c = abs(fract(p / cell - 0.5) - 0.5) * cell / px;
    return 1.0 - min(min(c.x, c.y), 1.0);
}
void main() {
    bool zup = eye.w > 0.5;
    vec2 p = zup ? world.xy : world.xz;
    vec2 px = max(fwidth(p), vec2(1e-7));
    float d = max(px.x, px.y);
    float a = 0.0;
    for (int i = 0; i < 4; i++) {
        float cell = pow(10.0, float(i - 1));
        a += line(p, cell, px) * (1.0 - smoothstep(cell * 0.06, cell * 0.25, d)) * (i == 0 ? 0.6 : 0.55);
    }
    vec3 rgb = colour.rgb;
    float ax = 1.0 - min(abs(p.y) / px.y, 1.0);
    float az = 1.0 - min(abs(p.x) / px.x, 1.0);
    if (ax > 0.0) { rgb = mix(rgb, vec3(0.8, 0.3, 0.3), ax); a = max(a, ax * 1.4); }
    if (az > 0.0) { rgb = mix(rgb, vec3(0.3, 0.45, 0.85), az); a = max(a, az * 1.4); }
    vec3 v = normalize(world - eye.xyz);
    float grazing = abs(zup ? v.z : v.y);
    a *= smoothstep(0.0, 0.12, grazing);
    a = min(a, 1.0) * colour.a;
    if (a < 0.004) discard;
    outColor = vec4(rgb, a);
}"""
# The selection's tint, in place of usdview's solid yellow: a pale warm wash, see-through
HIGHLIGHT = (1.0, 0.85, 0.45, 0.28)


NO_IMAGING = ("This copy of OpenUSD has no imaging (it's usd-core from pip), so there is no viewport. "
              "Run setup_viewport.bat in the entity-composer folder to switch the tools to OpenUSD with usdview.")


def available():
    """(True, "") if the viewport can be made, else (False, reason)."""
    try:
        import pxr.Usdviewq  # noqa: F401
    except ImportError:
        return False, NO_IMAGING
    try:
        import OpenGL  # noqa: F401
        from pxr.Usdviewq.stageView import StageView  # noqa: F401
    except Exception as ex:
        return False, f"usdview's viewport could not be loaded: {ex}"
    return True, ""



# ---------------------------------------------------------------------------------------- materials
# Storm, the viewport's renderer, reads a material's universal output (UsdPreviewSurface) and its MaterialX
# and glslfx ones, never Karma's (kma:). A material made only for Karma would draw as the grey fallback,
# though its network is usually MaterialX that Storm can draw. So, in Material shading, the viewport points
# a Storm output at the MaterialX surface shader Karma's output leads to, skipping what sits inside node
# graphs (Karma-only layers such as flakes). It does that in the material's own layer, in memory only,
# because materials inside instances can't be edited from the stage, and takes it out again when the
# shading changes or another file is shown. Nothing is ever saved.
STORM_SURFACES = ("outputs:surface", "outputs:mtlx:surface", "outputs:glslfx:surface")


def _storm_can_draw(material):
    return any(material.GetAttribute(n) and material.GetAttribute(n).HasAuthoredConnections()
               for n in STORM_SURFACES)


def _surface_for_storm(stage, material):
    """(shader prim, its output's name, the Storm output to connect) that Karma's surface leads to, or None."""
    a = material.GetAttribute("outputs:kma:surface")
    if not a or not a.HasAuthoredConnections():
        return None
    queue, seen = list(a.GetConnections()), set()
    while queue and len(seen) < 200:
        target = queue.pop(0)
        if target in seen:
            continue
        seen.add(target)
        p = stage.GetPrimAtPath(target.GetPrimPath())
        if not p:
            continue
        if p.GetTypeName() == "Shader":
            ida = p.GetAttribute("info:id")
            sid = (ida.Get() if ida else "") or ""
            if (sid.endswith("_surfaceshader") or sid == "UsdPreviewSurface") and \
                    p.GetParent().GetTypeName() != "NodeGraph":
                outs = [x.GetName() for x in p.GetAttributes() if x.GetName().startswith("outputs:")]
                if outs:
                    return p, outs[0], ("outputs:surface" if sid == "UsdPreviewSurface" else "outputs:mtlx:surface")
            for x in p.GetAttributes():
                if x.GetName().startswith("inputs:") and x.HasAuthoredConnections():
                    queue += x.GetConnections()
        elif target.IsPropertyPath():
            x = p.GetAttribute(target.name)
            if x and x.HasAuthoredConnections():
                queue += x.GetConnections()
    return None


def _spec(prim, layer=None, type_name=None):
    for s in prim.GetPrimStack():
        if (layer is None or s.layer == layer) and (type_name is None or s.typeName == type_name):
            return s
    return None


def show_karma_materials(stage):
    """Point Storm at the MaterialX surface of every material made only for Karma. Returns what to undo:
    [(layer, attribute path)]."""
    from pxr import Sdf, Usd, UsdShade
    done, seen = [], set()
    for m in stage.Traverse(Usd.TraverseInstanceProxies()):
        if not m.IsA(UsdShade.Material) or _storm_can_draw(m):
            continue
        found = _surface_for_storm(stage, m)
        ms = _spec(m, type_name="Material")
        if not found or ms is None:
            continue
        shader, out, storm_out = found
        ss = _spec(shader, layer=ms.layer)
        key = (ms.layer.identifier, str(ms.path))
        if ss is None or key in seen or storm_out in ms.attributes:
            continue
        seen.add(key)
        spec = Sdf.AttributeSpec(ms, storm_out, Sdf.ValueTypeNames.Token)
        spec.connectionPathList.explicitItems = [ss.path.AppendProperty(out)]
        done.append((ms.layer, spec.path))
    return done


def undo_karma_materials(done):
    for layer, path in done:
        owner = layer.GetPrimAtPath(path.GetPrimPath())
        spec = layer.GetPropertyAtPath(path)
        if owner and spec:
            owner.RemoveProperty(spec)


# name: (rotTheta, rotPhi) of usdview's free camera, the up axis being up
VIEW_ANGLES = {"Front": (0, 0), "Back": (180, 0), "Right": (-90, 0), "Left": (90, 0), "Top": (0, 90),
               "Bottom": (0, -90)}
VIEW_KEYS = {"Front": "1", "Right": "3", "Top": "7"}         # Blender's numpad keys


class DragButton(QToolButton):
    """A round navigation button that moves the camera while it's dragged, like Blender's."""
    dragged = Signal(float, float)

    def __init__(self, icon, tip, parent=None):
        super().__init__(parent, objectName="gizmo")
        self.setIcon(theme.ui_icon(icon))
        self.setToolTip(tip)
        self.setFixedSize(30, 30)
        self.setCursor(Qt.SizeAllCursor)
        self._last = None

    def mousePressEvent(self, e):
        self._last = e.globalPosition()
        self.setDown(True)

    def mouseMoveEvent(self, e):
        if self._last is not None:
            p = e.globalPosition()
            self.dragged.emit(p.x() - self._last.x(), p.y() - self._last.y())
            self._last = p

    def mouseReleaseEvent(self, e):
        self._last = None
        self.setDown(False)


def _tool(icon=None, text="", tip="", checkable=False, menu=None, parent=None):
    b = QToolButton(parent, objectName="vp")
    if icon:
        b.setIcon(theme.ui_icon(icon))
    if text:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if icon else Qt.ToolButtonTextOnly)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    if menu is not None:
        b.setMenu(menu)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setProperty("popup", True)
    b.setFocusPolicy(Qt.NoFocus)
    return b


def _arrow(menu, tip):
    b = QToolButton(objectName="vpArrow")
    b.setMenu(menu)
    b.setPopupMode(QToolButton.InstantPopup)
    b.setToolTip(tip)
    b.setFixedWidth(16)
    b.setFocusPolicy(Qt.NoFocus)
    return b


def _group(*widgets):
    f = QFrame(objectName="vpGroup")
    h = QHBoxLayout(f)
    h.setContentsMargins(2, 1, 2, 1)
    h.setSpacing(1)
    for w in widgets:
        h.addWidget(w)
    return f


class Viewport(QWidget):
    """A StageView under a Blender-like header. primPicked(path) is emitted when a prim is Ctrl+clicked
    in the view."""

    primPicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = self.view = None
        self.purpose = "proxy"
        self.shading = "solid"
        self.persp_fov = None
        self.material_edits = []

        head = QFrame(objectName="vpHeader")
        bar = QHBoxLayout(head)
        bar.setContentsMargins(6, 3, 6, 3)
        bar.setSpacing(2)

        # left: menus
        view_menu = QMenu(self)
        self.a_frame = view_menu.addAction("Frame All", self.frame_all)
        self.a_frame.setShortcuts([QKeySequence("F"), QKeySequence("Shift+A")])     # Shift+A: Houdini's
        self.a_frame_sel = view_menu.addAction("Frame Selected", self.frame_selected)
        self.a_frame_sel.setShortcut(".")
        view_menu.addSeparator()
        self.a_ortho = view_menu.addAction("Orthographic", self.toggle_ortho)
        self.a_ortho.setCheckable(True)
        self.a_ortho.setShortcut("5")
        axes = view_menu.addMenu("Viewpoint")
        for name in VIEW_ANGLES:
            a = axes.addAction(name, lambda n=name: self.look_from(n))
            if name in VIEW_KEYS:
                a.setShortcut(VIEW_KEYS[name])
        mask = view_menu.addMenu("Camera Mask")
        mask.setToolTipsVisible(True)
        mg = QActionGroup(self)
        self.mask_actions = {}
        for name, label, tip in (("dim", "Dim", "Darken what lies outside the camera's film gate"),
                                 ("opaque", "Opaque", "Draw only what the camera sees"),
                                 ("off", "Off", "Fill the view, whatever the camera's aspect ratio")):
            a = mask.addAction(label, lambda n=name: self.set_mask(n))
            a.setCheckable(True)
            a.setToolTip(tip)
            mg.addAction(a)
            self.mask_actions[name] = a
        self.mask = "dim"
        self.mask_actions["dim"].setChecked(True)
        view_menu.addSeparator()
        self.a_pointer = view_menu.addAction("Orbit at Pointer")
        self.a_pointer.setCheckable(True)
        self.a_pointer.setChecked(True)
        self.a_pointer.setToolTip("Orbit and zoom about the surface under the pointer, like Blender's Auto Depth "
                                  "and Zoom to Mouse Position. Off: about the camera's centre, as in usdview")
        self.a_pointer.toggled.connect(lambda on: setattr(self.view, "around_pointer", on))
        view_menu.setToolTipsVisible(True)
        bar.addWidget(_tool(text="View", menu=view_menu, tip="Framing, viewpoints and navigation"))

        self.camera_menu = QMenu(self)
        self.camera_group = QActionGroup(self)
        self.camera_btn = _tool("camera", "Free camera", "Look through the free camera or a camera in the stage",
                                menu=self.camera_menu)
        self.camera_btn.setMaximumWidth(240)
        bar.addWidget(self.camera_btn)

        purpose_menu = QMenu(self)
        group = QActionGroup(self)
        self.purpose_actions = {}
        for name in PURPOSES:
            a = purpose_menu.addAction(name.capitalize(), lambda n=name: self.set_purpose(n))
            a.setCheckable(True)
            a.setChecked(name == self.purpose)
            group.addAction(a)
            self.purpose_actions[name] = a
        self.purpose_btn = _tool("purpose", "Proxy", "Which purpose to show (geometry with no purpose always "
                                 "shows)", menu=purpose_menu)
        bar.addWidget(self.purpose_btn)

        pick_menu = QMenu(self)
        pick_group = QActionGroup(self)
        self.pick_actions = {}
        self.pick_level = QSettings("Myreze", "Workbench").value("viewport/pick", "prim")
        if self.pick_level not in dict((n, k) for n, _l, k in PICK_LEVELS):
            self.pick_level = "prim"
        for name, label, _kind in PICK_LEVELS:
            a = pick_menu.addAction(label, lambda n=name: self.set_pick_level(n))
            a.setCheckable(True)
            a.setChecked(name == self.pick_level)
            pick_group.addAction(a)
            self.pick_actions[name] = a
        self.pick_btn = _tool("select", "Prim", "What Ctrl+click picks in the view: the prim hit, or the nearest "
                              "subcomponent, component, group or assembly above it", menu=pick_menu)
        bar.addWidget(self.pick_btn)
        self._show_pick_level()

        bar.addStretch()

        # right: overlays, then shading
        ov = QMenu(self)
        self.a_wire = ov.addAction("Wireframe", self._apply)
        self.a_wire.setShortcut("W")
        self.a_bbox = ov.addAction("Bounding Box", self._apply)
        self.a_axes = ov.addAction("Axes", self._apply)
        self.a_cams = ov.addAction("Cameras", self._apply)
        self.a_cams.setToolTip("Scene cameras drawn as guides, as in Houdini (not the one looked through)")
        self.a_light_guides = ov.addAction("Lights", self._apply)
        self.a_light_guides.setToolTip("The stage's lights drawn as guides: area lights at their real size, an arrow "
                                       "for where a light points. Lighting with them is Shading's Scene Lights")
        self.a_grid = ov.addAction("Grid", self._apply)
        self.a_grid.setToolTip("A floor grid through the origin, without end: one-unit cells, every tenth line "
                               "brighter")
        self.a_high = ov.addAction("Selection Highlight", self._apply)
        self.a_high.setToolTip("Tint what's picked. Off: only its bounding box shows it")
        ov.setToolTipsVisible(True)
        for a, on in ((self.a_wire, False), (self.a_bbox, True), (self.a_axes, True), (self.a_cams, True),
                      (self.a_light_guides, True), (self.a_grid, True), (self.a_high, True)):
            a.setCheckable(True)
            a.setChecked(on)
        self.overlays = _tool("overlays", tip="Overlays: wireframe, bounding box, axes, cameras, lights, grid and the "
                                              "selection highlight. Off hides them all",
                              checkable=True)
        self.overlays.setChecked(True)
        self.overlays.toggled.connect(self._apply)
        bar.addWidget(_group(self.overlays, _arrow(ov, "Overlays")))
        bar.addSpacing(6)

        self.shade_btns = {}
        sg = QButtonGroup(self)
        sg.setExclusive(True)
        for name, tip in (("wire", "Wireframe"), ("solid", "Solid: the default grey material"),
                          ("material", "Material preview, as Storm draws it: a material's preview "
                                       "(UsdPreviewSurface) or MaterialX network. For a material made only for "
                                       "Karma, its MaterialX surface, without Karma-only nodes such as flakes")):
            b = _tool(f"shade_{name}", tip=tip, checkable=True)
            b.setChecked(name == self.shading)
            b.clicked.connect(lambda _=False, n=name: self.set_shading(n))
            sg.addButton(b)
            self.shade_btns[name] = b
        sh = QMenu(self)
        self.a_lights = sh.addAction("Scene Lights", self._apply)
        self.a_lights.setCheckable(True)
        self.a_lights.setToolTip("Light with the stage's own lights instead of a headlight. Lights set up for "
                                 "Karma can look very dark or black in Storm")
        self.a_cull = sh.addAction("Backface Culling", self._apply)
        self.a_cull.setCheckable(True)
        sh.setToolTipsVisible(True)
        bar.addWidget(_group(*self.shade_btns.values(), _arrow(sh, "Shading")))

        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.lay.addWidget(head)
        self.timeline = Timeline(self)
        self.timeline.frameChanged.connect(self._frame_changed)
        self.lay.addWidget(self.timeline)           # the view goes between the header and the timeline
        self.setToolTip("")
        for a in (self.a_frame, self.a_frame_sel, self.a_ortho, self.a_wire, *axes.actions()):
            a.setShortcutContext(Qt.WidgetShortcut)    # the menu only shows the keys; the shortcut below acts
            for keys in a.shortcuts():              # wherever the focus is, while the viewport shows: a text
                QShortcut(keys, self, activated=a.trigger, context=Qt.WindowShortcut)    # field keeps what's typed
        tl = self.timeline
        for keys, d in (("Space", 1), ("Shift+Space", -1)):     # the same, while there's a timeline to play
            QShortcut(QKeySequence(keys), tl, activated=lambda d=d: tl.toggle(d), context=Qt.WindowShortcut)
        for keys, slot in (("Left", lambda: tl.step(-1)), ("Right", lambda: tl.step(1)),     # a tree's too: here only
                           ("Shift+Left", tl.to_start), ("Shift+Right", tl.to_end),
                           ("Up", lambda: tl.jump_key(1)), ("Down", lambda: tl.jump_key(-1))):
            QShortcut(QKeySequence(keys), self, activated=slot, context=Qt.WidgetWithChildrenShortcut)
        self.new_view()

    def new_view(self):
        """A fresh StageView, with the header's settings. Used for every new document: Storm loses its
        lights when a scene camera is picked after the stage of another document was shown."""
        from pxr.Usdviewq import stageView as usdview_stage_view
        from pxr.Usdviewq.stageView import StageView
        # usdview keeps the camera mask's GL objects on its classes, shared by every StageView. A new view has a
        # new GL context, where the old ones don't exist: drawing the mask with them fails on every frame.
        for cls in (usdview_stage_view.OutlineRect, usdview_stage_view.FilledRect):
            cls._glslProgram, cls._vbo, cls._vao = None, 0, 0
        try:                                        # usdview's highlight colours are module-wide: soften its yellow
            from pxr import Gf
            from pxr.Usdviewq import viewSettingsDataModel
            viewSettingsDataModel._HIGHLIGHT_COLORS_DICT["Yellow"] = Gf.Vec4f(*HIGHLIGHT)
        except Exception:
            pass
        NavStageView = nav_stage_view()
        self.timeline.stop()
        if self.view is not None:
            self.close_renderer()
            self.lay.removeWidget(self.view)
            self.view.deleteLater()
        self.model = StageView.DefaultDataModel()
        vs = self.model.viewSettings
        vs.showHUD = False
        vs.autoComputeClippingPlanes = True            # near and far from what's in view, not 1 to 2,000,000
        self.view = NavStageView(dataModel=self.model)
        self.view.around_pointer = self.a_pointer.isChecked()
        self.view.signalSwitchedToFreeCam.connect(self._to_free_camera)
        self.view.signalPrimSelected.connect(self._picked)
        self.view.emptyClicked.connect(lambda: self.primPicked.emit(""))
        self.view.drawn.connect(self.timeline.note_drawn)
        self.view.setToolTip("A Storm preview (OpenGL), not a Karma render. Drag: orbit · Shift or middle-drag: "
                             "pan · right-drag or wheel: zoom · Ctrl+click: pick")
        self.view.setFocusPolicy(Qt.ClickFocus)     # usdview's takes none: a click wouldn't turn on the play keys
        self.view.installEventFilter(self)
        try:                                        # the film gate outline: light grey, not usdview's black
            from pxr import Gf
            self.view._maskOutline._outlineColor = Gf.ConvertDisplayToLinear(Gf.Vec4f(0.62, 0.62, 0.65, 1.0))
        except Exception:
            pass
        self._make_gizmo()
        self.set_purpose(self.purpose)
        self._apply()
        self.lay.insertWidget(1, self.view, 1)
        self.shown = False

    # ------------------------------------------------------------------ navigation buttons
    def _make_gizmo(self):
        g = QWidget(self.view)
        g.setAttribute(Qt.WA_TranslucentBackground)
        v = QVBoxLayout(g)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        zoom = DragButton("zoom", "Drag to zoom")
        zoom.dragged.connect(lambda dx, dy: self._nav("zoom", dx, dy))
        pan = DragButton("pan", "Drag to pan")
        pan.dragged.connect(lambda dx, dy: self._nav("pan", dx, dy))
        self.ortho_btn = QToolButton(objectName="gizmo")
        self.ortho_btn.setCheckable(True)
        self.ortho_btn.setFixedSize(30, 30)
        self.ortho_btn.setIcon(theme.ui_icon("persp"))
        self.ortho_btn.setToolTip("Perspective / orthographic (5)")
        self.ortho_btn.clicked.connect(self.toggle_ortho)
        fit = QToolButton(objectName="gizmo")
        fit.setFixedSize(30, 30)
        fit.setIcon(theme.ui_icon("frame"))
        fit.setToolTip("Frame all (F)")
        fit.clicked.connect(self.frame_all)
        for b in (zoom, pan, self.ortho_btn, fit):
            b.setFocusPolicy(Qt.NoFocus)
            v.addWidget(b)
        g.adjustSize()
        self.gizmo = g
        self._place_gizmo()

    def _place_gizmo(self):
        if self.view is not None and getattr(self, "gizmo", None) is not None:
            self.gizmo.move(self.view.width() - self.gizmo.width() - 10, 10)
            self.gizmo.raise_()

    def eventFilter(self, obj, event):
        if obj is self.view and event.type() == QEvent.Resize:
            self._place_gizmo()
        return super().eventFilter(obj, event)

    def _nav(self, how, dx, dy):
        v = self.view
        if self.model.stage is None:
            return
        v.switchToFreeCamera()
        cam = self.model.viewSettings.freeCamera
        if how == "zoom":
            v.zoom_about(None, 1 + 0.005 * dy)
        else:
            per_pixel = cam.ComputePixelsToWorldFactor(float(v.GetPhysicalWindowSize()[1])) * v.devicePixelRatioF()
            cam.Truck(-dx * per_pixel, dy * per_pixel)
        v.updateGL()

    def toggle_ortho(self):
        v = self.view
        if self.model.stage is None:
            return
        v.switchToFreeCamera()
        cam = self.model.viewSettings.freeCamera
        if cam.orthographic:
            cam.orthographic = False
            cam.fov = self.persp_fov or FREE_FOV
        else:
            self.persp_fov = cam.fov
            height = 2 * cam.dist * math.tan(math.radians(cam.fov / 2))
            cam.orthographic = True
            cam.fov = height
        self._sync_ortho()
        v.updateGL()

    def _sync_ortho(self):
        cam = self.model.viewSettings.freeCamera if self.model else None
        on = bool(cam and cam.orthographic)
        self.ortho_btn.setChecked(on)
        self.ortho_btn.setIcon(theme.ui_icon("ortho" if on else "persp"))
        self.a_ortho.setChecked(on)

    def look_from(self, name):
        """Blender's numpad views: Front, Right, Top and their opposites, about the camera's centre."""
        if self.model.stage is None:
            return
        self.view.switchToFreeCamera()
        cam = self.model.viewSettings.freeCamera
        cam.rotTheta, cam.rotPhi = VIEW_ANGLES[name]
        cam._rotPsi = 0.0
        self.view.updateGL()
        self.view._settle_clipping()

    # ------------------------------------------------------------------ stage
    def set_stage(self, stage, frame=True, new_doc=False):
        """Show stage. With frame=False the camera, the chosen scene camera and the frame stay where they
        were: the same document recomposed after an edit, or with new_doc another document looked at from
        the same spot. Another document always starts a fresh view, with its own bounds and clipping."""
        from pxr import Usd, UsdGeom
        vs = self.model.viewSettings
        keep_cam = vs.freeCamera.clone() if (not frame and vs.freeCamera is not None) else None
        if keep_cam is not None and stage is not None and \
                keep_cam._isZUp != (UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z):
            keep_cam, frame = None, True            # the other up axis: that spot means nothing here
        keep_path = self.camera_path() if not frame else ""
        if (frame or new_doc) and self.shown:       # another document: start from a fresh view
            self.new_view()
            vs = self.model.viewSettings
            if keep_cam is not None:                # the spot stays; what was measured from it is the old scene's
                keep_cam._closestVisibleDist = keep_cam._lastFramedClosestDist = None
        self.shown = stage is not None
        vs.cameraPrim = None                        # replacing the stage under a scene camera breaks Storm's lights
        self._apply()
        if stage is not self.model.stage:
            # Storm's engine fills itself from the first stage it draws and never looks at another.
            # A recomposed stage (Payloads toggled, an edit) needs a new engine, or the view keeps
            # drawing the old one: geometry that should be gone, variants that never change.
            self.close_renderer()
        self.model.stage = stage
        self._materials()
        if stage is None:
            self.timeline.setVisible(False)
            self.view.camerasWithGuides = []
            self.view.lights = []
            return
        timed = stage.HasAuthoredTimeCodeRange()
        start, end = (int(round(stage.GetStartTimeCode())), int(round(stage.GetEndTimeCode()))) if timed else (0, 0)
        self.timeline.set_range(start, end, stage.GetFramesPerSecond() or stage.GetTimeCodesPerSecond(),
                                keep=not frame)
        self.timeline.setVisible(end > start)
        self.model.currentFrame = Usd.TimeCode(self.timeline.frame) if timed else Usd.TimeCode.EarliestTime()
        cameras = [str(p.GetPath()) for p in stage.Traverse() if p.IsA(UsdGeom.Camera)]
        self.view.camerasWithGuides = [stage.GetPrimAtPath(c) for c in cameras]
        self.view.lights = find_lights(stage)
        self._fill_cameras(cameras, keep_path if keep_path in cameras else "")
        if keep_cam is not None:
            vs.freeCamera = keep_cam
        self._fit(reset=frame)
        self._sync_ortho()
        if keep_path and keep_path in cameras:      # back to the scene camera once the new stage has drawn
            QTimer.singleShot(0, lambda: self.use_camera(keep_path))
        self._update_keys()

    def _fill_cameras(self, cameras, current):
        self.camera_menu.clear()
        for a in self.camera_group.actions():
            self.camera_group.removeAction(a)
        for path in [""] + cameras:
            a = self.camera_menu.addAction(path or "Free camera", lambda p=path: self.use_camera(p))
            a.setCheckable(True)
            a.setData(path)
            a.setChecked(path == current)
            self.camera_group.addAction(a)
            if not path and cameras:
                self.camera_menu.addSeparator()
        self._camera_label(current)

    def _camera_label(self, path):
        self.camera_btn.setText(path.rsplit("/", 1)[-1] if path else "Free camera")
        self.camera_btn.setToolTip(path or "The free camera. Pick a camera in the stage here")

    def camera_path(self):
        a = self.camera_group.checkedAction()
        return a.data() if a else ""

    def use_camera(self, path):
        stage = self.model.stage
        for a in self.camera_group.actions():
            a.setChecked(a.data() == path)
        self._camera_label(path)
        self.model.viewSettings.cameraPrim = stage.GetPrimAtPath(path) if (stage and path) else None
        self._apply()                               # the mask follows the camera
        self.view.updateView()
        self._update_keys()

    def frame_all(self):
        self.model.selection.clearPrims()
        self.use_camera("")
        self._fit(reset=True)

    def frame_selected(self):
        """Frame what's picked in the tree or the view; with nothing picked, everything."""
        if self.model.stage is None:
            return
        if not self.model.selection.getPrimPaths():
            return self.frame_all()
        self.use_camera("")
        self._fit(reset=True)

    def refresh(self):
        """Redraw after the stage changed in place (a variant shown): new bounds, the camera kept."""
        if self.model.stage is not None:
            self.view.lights = find_lights(self.model.stage)
        self._materials()
        self._fit(reset=False)

    def _materials(self):
        """In Material shading, let Storm draw materials made only for Karma (see show_karma_materials).
        Undone first, so it follows the stage, and undone for good in any other shading."""
        undo_karma_materials(self.material_edits)
        self.material_edits = []
        stage = self.model.stage if self.model else None
        if stage is not None and self.shading == "material":
            try:
                self.material_edits = show_karma_materials(stage)
            except Exception:
                self.material_edits = []

    def _fit(self, reset):
        """Recompute the bounds, scale the camera's near plane to them, then draw (and frame, with reset)."""
        v = self.view
        try:
            # usdview caches bounds and only clears them when the stage is replaced, not when it changes
            # (a variant switch, an edit): without this the box shows the first variant looked at.
            self.model._clearCaches()
            v.recomputeBBox()
            r = v._bbox.ComputeAlignedRange()
            size = 0.0 if r.IsEmpty() else max(r.GetSize())
            v.fit_clipping_to(size)
            v.camera_guide_size = min(max(size * 0.15, 0.05), 1.0) if size > 0 else 1.0   # Blender's is 1 m
            v._light_guides = None                  # their size follows
            cam = self.model.viewSettings.freeCamera
            if cam is not None and size > 0:
                cam._selSize = size                 # usdview's first near plane, before a pick, is a tenth of it
        except Exception:
            pass
        v.updateView(resetCam=reset)

    def select(self, path):
        """Highlight the prim at path (a string), or clear the highlight for "". The point instance just
        picked in the view stays that one instance."""
        from pxr import Sdf
        ip = self.view.instance_pick
        if not (path and ip and ip[0] == path):
            self.view.instance_pick = ip = None
        try:
            if path and ip:
                self.model.selection.setPrimPath(Sdf.Path(path), ip[2])
            elif path:
                self.model.selection.setPrimPath(Sdf.Path(path))
            else:
                self.model.selection.clearPrims()
        except Exception:
            pass                                  # a prim the view doesn't draw: nothing to highlight
        self._update_keys()

    def _update_keys(self):
        """Show on the timeline the frames where the picked prim, or else the camera looked through, has
        time samples."""
        stage = self.model.stage if self.model else None
        if stage is None or not self.timeline.isVisibleTo(self):
            return self.timeline.set_keys([])
        prim = None
        try:
            # Nothing picked is usdview's pseudo-root picked: that falls through to the camera.
            paths = [p for p in self.model.selection.getPrimPaths() if str(p) != "/"]
            prim = stage.GetPrimAtPath(paths[0]) if paths else None
        except Exception:
            prim = None
        if not prim:
            prim = self.model.viewSettings.cameraPrim
        if not prim or not prim.IsValid():
            return self.timeline.set_keys([])
        keys = set()
        for attr in prim.GetAttributes():
            try:
                keys.update(attr.GetTimeSamples())
            except Exception:
                pass
        self.timeline.set_keys(keys, prim.GetName())

    def close_renderer(self):
        undo_karma_materials(self.material_edits)
        self.material_edits = []
        try:
            self.view.closeRenderer()
        except Exception:
            pass

    # ------------------------------------------------------------------ settings
    def set_purpose(self, name):
        self.purpose = name
        for n, a in self.purpose_actions.items():
            a.setChecked(n == name)
        self.purpose_btn.setText(name.capitalize())
        vs = self.model.viewSettings
        vs.displayProxy, vs.displayRender, vs.displayGuide = (name == "proxy", name == "render", name == "guide")
        self.view.update()

    def set_mask(self, name):
        self.mask = name
        for n, a in self.mask_actions.items():
            a.setChecked(n == name)
        self._apply()

    def set_shading(self, name):
        self.shading = name
        for n, b in self.shade_btns.items():
            b.setChecked(n == name)
        self._materials()
        self._apply()

    def _apply(self, *_):
        """The header's shading and overlay choices, onto the view."""
        from pxr.Usdviewq.common import RenderModes
        vs = self.model.viewSettings
        ov = self.overlays.isChecked()
        for a in (self.a_wire, self.a_bbox, self.a_axes, self.a_cams, self.a_light_guides, self.a_grid,
                  self.a_high):
            a.setEnabled(ov)
        if self.shading == "wire":
            vs.renderMode = RenderModes.WIREFRAME
        elif ov and self.a_wire.isChecked():
            vs.renderMode = RenderModes.WIREFRAME_ON_SURFACE
        else:
            vs.renderMode = RenderModes.SMOOTH_SHADED
        vs.enableSceneMaterials = self.shading == "material"
        vs.showBBoxes = ov and self.a_bbox.isChecked()
        vs.enableSceneLights = self.a_lights.isChecked()  # off by default: Karma-scaled lights often render black in Storm
        vs.cullBackfaces = self.a_cull.isChecked()
        self.view.show_axes = ov and self.a_axes.isChecked()
        self.view.show_cameras, self.view.show_lights = self.a_cams.isChecked(), self.a_light_guides.isChecked()
        self.view._light_guides = None
        vs.displayCameraOracles = ov and (self.view.show_cameras or self.view.show_lights)
        self.view.show_grid = ov and self.a_grid.isChecked()
        from pxr.Usdviewq.common import SelectionHighlightModes
        vs.selHighlightMode = SelectionHighlightModes.ALWAYS if (ov and self.a_high.isChecked()) else \
            SelectionHighlightModes.NEVER
        # Through a scene camera, usdview fits the whole film gate in the view and masks the rest; the free camera
        # has no gate. usdview draws its partial mask at 0.45 of the colour's alpha, so the alpha here is above 1
        # on purpose: 1.6 x 0.45 = 0.72.
        from pxr.Usdviewq.common import CameraMaskModes
        through = vs.cameraPrim is not None             # only a scene camera has a gate to mask
        vs.cameraMaskMode = {"dim": CameraMaskModes.PARTIAL, "opaque": CameraMaskModes.FULL}.get(
            self.mask, CameraMaskModes.NONE) if through else CameraMaskModes.NONE
        vs.cameraMaskColor = (0.0, 0.0, 0.0, 1.6)
        vs.showMask_Outline = through and self.mask != "off"
        self.view.update()

    # ------------------------------------------------------------------ slots
    def set_pick_level(self, name):
        self.pick_level = name
        QSettings("Myreze", "Workbench").setValue("viewport/pick", name)
        self._show_pick_level()

    def _show_pick_level(self):
        for n, a in self.pick_actions.items():
            a.setChecked(n == self.pick_level)
        self.pick_btn.setText(dict((n, label) for n, label, _k in PICK_LEVELS)[self.pick_level])

    def _picked(self, path, instance=-1, top_path=None, top_index=-1, *_):
        """A Ctrl+click: the prim it picks, or nothing on empty space. Inside a point instancer's
        prototype, the one instance clicked."""
        kind = dict((n, k) for n, _l, k in PICK_LEVELS).get(self.pick_level, "")
        target = pick_target(self.model.stage, path, top_path, kind)
        self.view.instance_pick = point_instance(self.model.stage, target, top_path, top_index)
        self.primPicked.emit(target)
        if target:
            self.select(target)                     # the same prototype, another instance: the tree doesn't move
        QTimer.singleShot(0, self._update_keys)

    def _to_free_camera(self):
        """A drag through a scene camera leaves it for a free camera at the same spot."""
        for a in self.camera_group.actions():
            a.setChecked(not a.data())
        self._camera_label("")
        self._apply()
        self._update_keys()

    def _frame_changed(self, value, draw_now=False):
        """Show frame value. draw_now (playing Every Frame) draws it before returning, so no frame is skipped."""
        from pxr import Usd
        if self.model.stage is None:
            return
        self.model.currentFrame = Usd.TimeCode(value)
        self.view.updateView()
        if draw_now:
            self.view.repaint()
