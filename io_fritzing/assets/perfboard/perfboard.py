# -*- coding: utf-8 -*-
"""万能板（洞洞板）3D 模型生成器 —— 与 fritzing-parts-langhua 的 Perfboard 元件同源。

一块板 = 3 个对象（同一集合内）：
    Perfboard_<规格>            板身：蓝色 FR4，**真通孔**（孔阵 + 4 个安装孔）
    Perfboard_<规格>_Copper     铜箔：孔环（正反面各一份）+ 短边圆角矩形焊盘
    Perfboard_<规格>_Silk       丝印：底边数字 1..N + 左侧字母 A..（都逆时针 90°）+ 顶边尺寸 "<高>*<宽>mm"

尺寸口径与 Fritzing 元件完全一致（内部按 mil 算，1 mil = 0.0254 mm）：
  孔阵        cols x rows @ 2.54 mm，整体居中；列 -> 底边数字，行 -> 左侧字母（A 在左下）
  孔垫        孔 ⌀1.016 mm，孔环外径 1.98 mm
  短边焊盘    每条短边 N 个圆角矩形，朝板内 3.00 mm x 沿边 1.98 mm，圆角 0.51 mm
  安装孔      4 个角，⌀1.78 mm，**孔壁距板边 1.2 mm**
  板厚        总厚 1.6 mm（用户 2026-12-13 定 ✓）= 板身 + 正反面铜箔各 0.10 mm；
              焊盘/孔环/丝印都**高出板面**，斜看不会和板面共面打架

用法（Blender）：N 面板 -> 万能板工具 -> 选规格 -> 生成万能板
"""
import bpy
import bmesh
import math
from bpy.types import Panel, Operator, PropertyGroup
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty
from ..utils.material import create_material

# ── 物理量（只在这里定义一次）────────────────────────────────────────────
MIL = 0.0254                 # 1 mil = 0.0254 mm
PITCH_MIL = 100              # 孔距 2.54 mm

RING_RO = 39 * MIL           # 孔环外半径 0.9906 mm
HOLE_R = 20 * MIL            # 孔半径 0.508 mm（⌀1.016）
PAD_W = 118 * MIL            # 焊盘：朝板内 3.00 mm
PAD_H = 78 * MIL             # 焊盘：沿短边 1.98 mm（必须 < 2.54，否则连成一条）
PAD_R = 20 * MIL             # 焊盘圆角 0.51 mm
PAD_X = 70 * MIL             # 焊盘中心到板左边 1.78 mm
PAD_SEG = 4                  # 每个圆角的细分

MOUNT_R = 35 * MIL           # 安装孔半径 0.889 mm（⌀1.78）
MOUNT_XY = 82 * MIL          # 安装孔心到板边 2.08 mm（孔壁距边 1.2 mm）

BOARD_T = 1.6                # **总**厚度 mm（板身 + 正反面铜箔，用户定 2026-12-13）
COPPER_H = 0.10              # 铜箔厚度：做厚一点才看得见（实物 35 µm 斜看会共面打架）
COPPER_EMBED = 0.02          # 铜箔嵌进板身的深度：避开"铜底面/板面"共面
RING_GAP = 0.01              # 孔环内径比孔半径大一点点：避开"环内壁/孔壁"共面
SEG = 16                     # 圆周分段
SILK_SIZE = 42 * MIL         # 丝印字高（font-size 42 mil = 1.067 mm）

# ── 六个规格（尺寸, 列, 行, 短边焊盘数）——与 Fritzing 元件一一对应 ──────────
PERFBOARD_SIZES = (
    ("80x20", 27, 6, 4),
    ("70x30", 23, 10, 8),
    ("60x40", 19, 14, 12),
    ("70x50", 23, 18, 16),
    ("80x60", 27, 22, 20),
    ("90x70", 30, 25, 24),
)

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class PerfboardSpec(object):
    """一个规格的全部几何（mm）"""

    def __init__(self, size, cols, rows, pads):
        self.size = size
        self.cols, self.rows, self.pads = cols, rows, pads
        w_mm, h_mm = [int(v) for v in size.split("x")]
        # 与 Fritzing 元件同一取整口径：先换成整数 mil，再回算 mm
        self.w_mil = int(w_mm * 100 / 2.54 + 0.5)
        self.h_mil = int(h_mm * 100 / 2.54 + 0.5)
        self.W = self.w_mil * MIL
        self.H = self.h_mil * MIL
        self.pitch = PITCH_MIL * MIL
        self.gx0 = ((self.w_mil - (cols - 1) * PITCH_MIL) // 2) * MIL
        self.gy0 = ((self.h_mil - (rows - 1) * PITCH_MIL) // 2) * MIL
        self.pad_y0 = ((self.h_mil - (pads - 1) * PITCH_MIL) // 2) * MIL
        # 丝印位置：与 Fritzing 元件同一公式，但**要翻 y**
        #   Fritzing 的 y 向下（数字带挨着 y=H 那条底边）；Blender 的 y 向上，
        #   底边是 y=0 ⇒ 数字带 = 板边到末行铜环外缘之间的一半
        self.num_y = (self.H - (self.gy0 + (rows - 1) * self.pitch) - RING_RO) / 2.0
        self.let_x = (PAD_X + PAD_W / 2.0 + self.gx0 - RING_RO) / 2.0

    def hole_xy(self, c, r):
        """列 c(0 起)、行 r(0 = A，在下方) 的孔心"""
        return self.gx0 + c * self.pitch, self.gy0 + r * self.pitch

    def pad_xy(self, i):
        """第 i 个焊盘（0 起，从下往上）左右两个中心点"""
        y = self.pad_y0 + i * self.pitch
        return (PAD_X, y), (self.W - PAD_X, y)

    def silk_labels(self):
        """丝印文字：[(文字, x, y, 绕 Z 的旋转角度)]

        · 底边：数字 1..cols（逆时针 90°，字心对齐列轴线）
        · 左侧：字母 A..（逆时针 90°；A 在左下）
        · 顶边：尺寸 "<高>*<宽>mm"（水平，照实物；顶边只放尺寸，不放数字）
        坐标为"板中心在原点、板底在 z=0"的局部坐标。
        """
        ox, oy = -self.W / 2.0, -self.H / 2.0
        labels = []
        for c in range(self.cols):
            labels.append((str(c + 1), self.gx0 + c * self.pitch + ox,
                           self.num_y + oy, 90.0))
        for r in range(self.rows):
            labels.append((LETTERS[r], self.let_x + ox,
                           self.gy0 + r * self.pitch + oy, 90.0))
        labels.append(("%d*%dmm" % (int(round(self.H)), int(round(self.W))),
                       ox + self.W / 2.0, oy + (self.H - self.num_y), 0.0))
        return labels

    def summary(self):
        holes = self.cols * self.rows
        return ("%s mm：%d x %d 孔阵（%d 个通孔）+ 短边各 %d 个焊盘 = %d 个孔位"
                % (self.size, self.cols, self.rows, holes, self.pads,
                   holes + 2 * self.pads))


SPECS = dict((s[0], PerfboardSpec(*s)) for s in PERFBOARD_SIZES)


# ── bmesh 基本体 ────────────────────────────────────────────────────────
def _add_box(bm, x0, y0, z0, x1, y1, z1):
    v = [bm.verts.new(p) for p in (
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
    for f in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1),
              (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
        bm.faces.new([v[i] for i in f])


def _circle(bm, cx, cy, r, z, seg=SEG):
    return [bm.verts.new((cx + r * math.cos(2 * math.pi * i / seg),
                          cy + r * math.sin(2 * math.pi * i / seg), z))
            for i in range(seg)]


def _add_cylinder(bm, cx, cy, r, z0, z1, seg=SEG):
    top = _circle(bm, cx, cy, r, z1, seg)
    bot = _circle(bm, cx, cy, r, z0, seg)
    bm.faces.new(top)
    bm.faces.new(list(reversed(bot)))
    for i in range(seg):
        j = (i + 1) % seg
        bm.faces.new((bot[i], bot[j], top[j], top[i]))


def _add_annulus(bm, cx, cy, r_in, r_out, z0, z1, seg=SEG):
    """带厚度的圆环（孔环）"""
    ot = _circle(bm, cx, cy, r_out, z1, seg)
    it = _circle(bm, cx, cy, r_in, z1, seg)
    ob = _circle(bm, cx, cy, r_out, z0, seg)
    ib = _circle(bm, cx, cy, r_in, z0, seg)
    for i in range(seg):
        j = (i + 1) % seg
        bm.faces.new((ot[i], ot[j], it[j], it[i]))      # 顶面
        bm.faces.new((ob[j], ob[i], ib[i], ib[j]))      # 底面
        bm.faces.new((ob[i], ob[j], ot[j], ot[i]))      # 外壁
        bm.faces.new((it[i], it[j], ib[j], ib[i]))      # 内壁


def _rounded_rect_points(w, h, r, seg_per_corner=PAD_SEG):
    """以中心为原点的圆角矩形轮廓点"""
    r = min(r, w / 2.0, h / 2.0)
    cx, cy = w / 2.0 - r, h / 2.0 - r
    pts = []
    for ccx, ccy, a0 in ((cx, cy, 0), (-cx, cy, 90), (-cx, -cy, 180), (cx, -cy, 270)):
        for i in range(seg_per_corner + 1):
            a = math.radians(a0 + 90.0 * i / seg_per_corner)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return pts


def _add_rounded_rect_prism(bm, cx, cy, w, h, r, z0, z1):
    pts = _rounded_rect_points(w, h, r)
    top = [bm.verts.new((cx + px, cy + py, z1)) for px, py in pts]
    bot = [bm.verts.new((cx + px, cy + py, z0)) for px, py in pts]
    bm.faces.new(top)
    bm.faces.new(list(reversed(bot)))
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bot[i], bot[j], top[j], top[i]))


def _finish(bm, name, offset=None):
    """bmesh -> 新对象（整体平移 offset，法线统一朝外）"""
    if offset:
        bmesh.ops.translate(bm, verts=bm.verts, vec=offset)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _srgb(hex_color):
    """#rrggbb -> 线性 RGB（Blender 的 Base Color 是线性值）"""
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


C_BOARD = "#16385c"
C_COPPER = "#c9a063"
C_SILK = "#aebccb"


# ── 三个可见对象 ────────────────────────────────────────────────────────
def board_depth(thickness=BOARD_T, copper_h=COPPER_H):
    """板身（蓝板）本身的厚度 = 总厚 - 正反面铜箔各一份"""
    return max(0.2, float(thickness) - 2.0 * float(copper_h))


def create_board(spec, thickness=BOARD_T, holes=True, mounting_holes=True,
                 name=None, copper_h=COPPER_H):
    """板身：长方体减掉全部通孔（一次布尔，FAST 优先、EXACT 兜底）

    ★ 板身比总厚**薄两份铜箔**：正反面铜箔各占 copper_h，合起来仍是 1.6 mm，
      但焊盘/孔环能高出板面 ⇒ 斜看不会和板面共面打架（用户 2026-12-13 反馈 ✓）
    """
    name = name or "Perfboard_%s" % spec.size
    ox, oy = -spec.W / 2.0, -spec.H / 2.0     # 板中心在原点，板底在 z=0
    depth = board_depth(thickness, copper_h)
    bm = bmesh.new()
    _add_box(bm, ox, oy, copper_h, ox + spec.W, oy + spec.H, copper_h + depth)
    board = _finish(bm, name)

    cut_xy = []
    if holes:
        for c in range(spec.cols):
            for r in range(spec.rows):
                x, y = spec.hole_xy(c, r)
                cut_xy.append((x + ox, y + oy, HOLE_R))
    if mounting_holes:
        for x in (MOUNT_XY, spec.W - MOUNT_XY):
            for y in (MOUNT_XY, spec.H - MOUNT_XY):
                cut_xy.append((x + ox, y + oy, MOUNT_R))

    if cut_xy:
        bmc = bmesh.new()
        for x, y, r in cut_xy:
            _add_cylinder(bmc, x, y, r, -1.0, thickness + 1.0)
        cutter = _finish(bmc, name + "_Cutter")
        ok = _apply_boolean(board, cutter)
        bpy.data.objects.remove(cutter, do_unlink=True)
        if not ok:
            print("perfboard: 布尔失败，板身保留未打孔的实体")

    board.data.materials.clear()
    board.data.materials.append(create_material(
        "Perfboard_PCB", _srgb(C_BOARD), metallic=0.0, roughness=0.45))
    return board


def _boolean_solvers():
    """可用求解器，按"快 -> 稳"排序（★ Blender 5.0 把 FAST 改名成 FLOAT）"""
    ids = [e.identifier for e in
           bpy.types.BooleanModifier.bl_rna.properties['solver'].enum_items]
    order = [s for s in ("FAST", "FLOAT", "EXACT") if s in ids]
    return order or ids


def _apply_boolean(target, cutter):
    """减掉 cutter：先快速求解（4.2 的 FAST / 5.0 的 FLOAT），不行再 EXACT"""
    for solver in _boolean_solvers():
        mod = target.modifiers.new("HoleBoolean", 'BOOLEAN')
        mod.operation = 'DIFFERENCE'
        mod.object = cutter
        mod.solver = solver
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            eval_obj = target.evaluated_get(depsgraph)
            new_mesh = bpy.data.meshes.new_from_object(eval_obj)
        except Exception as e:                     # noqa: BLE001
            print("perfboard: 布尔求解失败(%s): %s" % (solver, e))
            target.modifiers.remove(mod)
            continue
        target.modifiers.remove(mod)
        old = target.data
        target.data = new_mesh
        new_mesh.name = old.name
        bpy.data.meshes.remove(old)
        _clean_mesh(target.data)
        return True
    return False


def _clean_mesh(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()


def create_copper(spec, thickness=BOARD_T, rings=True, pads=True, name=None,
                  copper_h=COPPER_H):
    """铜箔：孔环（正反面都有，**正反面不通**）+ 短边圆角矩形焊盘

    每份铜箔：底面比板面低 COPPER_EMBED（嵌进板身），顶面 = 标称总厚 ⇒
    既没有共面面、又保持总厚不变；孔环内径比孔半径大 RING_GAP，避开与孔壁共面。
    """
    name = name or "Perfboard_%s_Copper" % spec.size
    ox, oy = -spec.W / 2.0, -spec.H / 2.0
    top_of_slab = board_depth(thickness, copper_h) + copper_h   # 板身上表面
    z_lo = top_of_slab - COPPER_EMBED                           # 正面铜箔底
    z_hi = float(thickness)                                     # 正面铜箔顶 = 总厚
    z_lo_b = 0.0                                                # 反面铜箔底
    z_hi_b = copper_h + COPPER_EMBED                            # 反面铜箔顶（嵌进板身）
    r_in = HOLE_R + RING_GAP
    bm = bmesh.new()
    if rings:
        for c in range(spec.cols):
            for r in range(spec.rows):
                x, y = spec.hole_xy(c, r)
                _add_annulus(bm, x + ox, y + oy, r_in, RING_RO, z_lo, z_hi)
                _add_annulus(bm, x + ox, y + oy, r_in, RING_RO, z_lo_b, z_hi_b)
    if pads:
        for i in range(spec.pads):
            for x, y in spec.pad_xy(i):
                _add_rounded_rect_prism(bm, x + ox, y + oy, PAD_W, PAD_H, PAD_R,
                                        z_lo, z_hi)
                _add_rounded_rect_prism(bm, x + ox, y + oy, PAD_W, PAD_H, PAD_R,
                                        z_lo_b, z_hi_b)
    copper = _finish(bm, name)
    copper.data.materials.clear()
    copper.data.materials.append(create_material(
        "Perfboard_Copper", _srgb(C_COPPER), metallic=1.0, roughness=0.35))
    return copper


def create_silk(spec, thickness=BOARD_T, name=None, font_size=SILK_SIZE,
                copper_h=COPPER_H):
    """丝印：底边数字（逆时针 90°、字心对齐列轴线）+ 左侧字母 + 顶边尺寸文字

    ★ 文字做成**有厚度**的实体（高出板面 SILK_H），斜看才不会和板面糊在一起
      （用户 2026-12-13 反馈 ✓）；丝印处没有铜箔，所以贴在板面、不贴铜箔顶面。
    """
    name = name or "Perfboard_%s_Silk" % spec.size
    slab_top = board_depth(thickness, copper_h) + copper_h
    silk_h = max(0.02, copper_h * 0.8)          # 比铜箔略低一点，别盖过焊盘
    base = bpy.data.curves.new(name + "_Font", 'FONT')
    base.size = font_size
    base.align_x = 'CENTER'
    base.align_y = 'CENTER'
    base.extrude = silk_h / 2.0                 # 文字沿 ±Z 各长出 extrude ⇒ 总高 silk_h

    objs = []
    for text, x, y, rot_z in spec.silk_labels():
        body = base.copy()
        body.body = text
        obj = bpy.data.objects.new("%s_%s" % (name, text.replace("*", "x")), body)
        obj.location = (x, y, slab_top + silk_h / 2.0)   # 底面正好落在板面上
        obj.rotation_euler = (0.0, 0.0, math.radians(rot_z))
        bpy.context.scene.collection.objects.link(obj)
        objs.append(obj)
    bpy.data.curves.remove(base)

    silk = _join_objects(objs, name)
    if silk is not None:
        silk.data.materials.clear()
        silk.data.materials.append(create_material(
            "Perfboard_Silk", _srgb(C_SILK), metallic=0.0, roughness=0.7))
    return silk


def _join_objects(objs, name):
    """一批对象转网格并合并成一个（失败时退回第一个，保证不炸）"""
    if not objs:
        return None
    if len(objs) == 1:
        return objs[0]
    view_layer = bpy.context.view_layer
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    view_layer.objects.active = objs[0]
    try:
        bpy.ops.object.convert(target='MESH')
        bpy.ops.object.join()
        joined = view_layer.objects.active
        joined.name = name
        joined.data.name = name
        return joined
    except RuntimeError as e:                      # noqa: BLE001
        print("perfboard: 合并丝印失败: %s" % e)
        return objs[0]


def create_perfboard(size="80x60", thickness=BOARD_T, holes=True,
                     mounting_holes=True, rings=True, pads=True, silk=True,
                     collection=None, copper_h=COPPER_H):
    """生成一块万能板（板身 + 铜箔 + 丝印），返回所在集合

    `thickness` = **总厚**（板身 + 正反面铜箔）；铜箔各占 `copper_h`，
    板身 = thickness - 2*copper_h ⇒ 焊盘/孔环/文字都高出板面，斜看不糊。
    """
    spec = SPECS.get(size)
    if spec is None:
        raise ValueError("未知规格: %s" % size)
    thickness = float(thickness)
    copper_h = float(copper_h)
    if thickness <= 2.0 * copper_h + 0.2:
        copper_h = max(0.02, (thickness - 0.2) / 2.0)   # 铜箔别把板身吃干

    if collection is None:
        collection = bpy.data.collections.new("Perfboard_%s" % spec.size)
        bpy.context.scene.collection.children.link(collection)

    objects = [create_board(spec, thickness, holes, mounting_holes,
                            copper_h=copper_h)]
    if rings or pads:
        objects.append(create_copper(spec, thickness, rings, pads,
                                     copper_h=copper_h))
    if silk:
        s = create_silk(spec, thickness, copper_h=copper_h)
        if s is not None:
            objects.append(s)

    master = objects[0]
    master["perfboard_size"] = spec.size
    master["perfboard_holes"] = spec.cols * spec.rows
    master["perfboard_pads"] = spec.pads
    for obj in objects:
        for col in list(obj.users_collection):
            if col != collection:
                col.objects.unlink(obj)
        if obj.name not in collection.objects:
            collection.objects.link(obj)
    for obj in objects[1:]:
        obj.parent = master
        obj.matrix_parent_inverse = master.matrix_world.inverted()
    return collection


# ── Blender UI ─────────────────────────────────────────────────────────
_SIZE_ITEMS = [(s[0], "万能板 %s mm（%d x %d 孔，短边 %d 焊盘）"
                % (s[0], s[1], s[2], s[3]), s[0]) for s in PERFBOARD_SIZES]


class PerfboardProperties(PropertyGroup):
    size: EnumProperty(name="规格", items=_SIZE_ITEMS, default="80x60",
                       description="板子外形尺寸（与 Fritzing 元件一致）")
    thickness: FloatProperty(name="总厚度 (mm)", default=BOARD_T, min=0.6,
                             max=10.0, precision=2,
                             description="含正反面铜箔的总厚度，默认 1.6 mm")
    copper_height: FloatProperty(name="铜箔/文字凸起 (mm)", default=COPPER_H,
                                 min=0.02, max=0.4, precision=3,
                                 description="焊盘、孔环、丝印高出板面的高度；"
                                             "板身会自动减薄两份，总厚不变")
    holes: BoolProperty(name="孔阵", default=True,
                        description="挖出全部 2.54 mm 孔阵（真通孔）")
    mounting_holes: BoolProperty(name="安装孔", default=True,
                                 description="4 个角上的 ⌀1.8 mm 安装孔")
    rings: BoolProperty(name="孔环", default=True,
                        description="每个孔正反面的铜环（实物正反面不通，各画一份）")
    pads: BoolProperty(name="短边焊盘", default=True,
                       description="左右短边的圆角矩形焊盘")
    silk: BoolProperty(name="丝印", default=True,
                       description="底边数字 / 左侧字母（逆时针 90°）+ 顶边尺寸文字")


class OBJECT_OT_CreatePerfboard(Operator):
    """生成万能板（洞洞板）3D 模型"""
    bl_idname = "object.create_perfboard"
    bl_label = "生成万能板"
    bl_description = "按 Fritzing 元件的尺寸生成万能板 3D 模型（板身 + 铜箔 + 丝印）"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.perfboard_props
        try:
            coll = create_perfboard(
                size=props.size, thickness=props.thickness, holes=props.holes,
                mounting_holes=props.mounting_holes, rings=props.rings,
                pads=props.pads, silk=props.silk,
                copper_h=props.copper_height)
        except Exception as e:                      # noqa: BLE001
            self.report({'ERROR'}, "生成失败: %s" % e)
            return {'CANCELLED'}

        first = next(iter(coll.objects), None)
        if first is not None:
            bpy.ops.object.select_all(action='DESELECT')
            first.select_set(True)
            context.view_layer.objects.active = first
            for area in context.screen.areas if context.screen else []:
                if area.type == 'VIEW_3D':
                    with context.temp_override(area=area, region=area.regions[-1]):
                        bpy.ops.view3d.view_selected()
        self.report({'INFO'}, "已生成 " + SPECS[props.size].summary())
        return {'FINISHED'}


class VIEW3D_PT_Perfboard(Panel):
    """万能板生成器面板"""
    bl_label = "万能板生成器"
    bl_idname = "VIEW3D_PT_perfboard"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "万能板工具"
    bl_order = 1

    def draw(self, context):
        layout = self.layout
        props = context.scene.perfboard_props

        box = layout.box()
        box.label(text="规格", icon='MESH_GRID')
        box.prop(props, "size", text="")
        spec = SPECS.get(props.size)
        if spec is not None:
            col = box.column(align=True)
            col.label(text="外形 %.2f x %.2f mm" % (spec.W, spec.H))
            col.label(text="孔阵 %d x %d @ 2.54 mm" % (spec.cols, spec.rows))
            col.label(text="通孔 %d 个 + 焊盘 %d x2"
                      % (spec.cols * spec.rows, spec.pads))
            col.label(text="丝印 1..%d / A..%s / %d*%dmm"
                      % (spec.cols, LETTERS[spec.rows - 1],
                         int(round(spec.H)), int(round(spec.W))))

        box = layout.box()
        box.label(text="参数", icon='SETTINGS')
        box.prop(props, "thickness")
        box.prop(props, "copper_height")
        col = box.column(align=True)
        col.label(text="板身 %.2f mm（总厚 %.2f = 板身 + 铜箔 x2）"
                  % (board_depth(props.thickness, props.copper_height),
                     props.thickness))

        box = layout.box()
        box.label(text="生成哪些特征", icon='MOD_BOOLEAN')
        box.prop(props, "holes")
        box.prop(props, "mounting_holes")
        box.prop(props, "rings")
        box.prop(props, "pads")
        box.prop(props, "silk")

        row = layout.box().row()
        row.scale_y = 1.8
        row.operator("object.create_perfboard", text="生成万能板", icon='ADD')


def menu_import_perfboard(self, _):
    self.layout.operator(OBJECT_OT_CreatePerfboard.bl_idname,
                         text="万能板 (Perfboard)")


classes = (
    PerfboardProperties,
    OBJECT_OT_CreatePerfboard,
    VIEW3D_PT_Perfboard,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.perfboard_props = PointerProperty(type=PerfboardProperties)
    try:
        bpy.types.TOPBAR_MT_file_import.append(menu_import_perfboard)
    except (AttributeError, RuntimeError):
        pass
    print("万能板生成器已注册")


def unregister():
    try:
        bpy.types.TOPBAR_MT_file_import.remove(menu_import_perfboard)
    except (AttributeError, RuntimeError):
        pass
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    try:
        del bpy.types.Scene.perfboard_props
    except AttributeError:
        pass
    print("万能板生成器已注销")


if __name__ == "__main__":
    register()
