# -*- coding: utf-8 -*-
"""万能板生成器自检（在 Blender 里跑）：

    blender --background --factory-startup --python test/test_perfboard.py

检查内容（六个规格逐个过）：
  ① 外形尺寸 = 标称值（宽 x 高 x 1.6 mm）
  ② 每个孔的孔心**真的是通的**（从上方打射线穿不过板身）
  ③ 孔与孔之间**有料**（射线能打到板身）
  ④ 丝印里数字/字母全在**下边和左边**、尺寸文字在**顶边**且水平
  ⑤ 铜箔 / 丝印对象的顶点数随孔数增长（不是空对象）
  ⑥ 关掉铜箔、丝印时只留板身
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402
from io_fritzing.assets.perfboard import perfboard as pb  # noqa: E402

TOL = 0.05          # mm
THICKNESS = 1.6


def wipe():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def find(coll, word):
    for obj in coll.objects:
        if word in obj.name:
            return obj
    return None


def check(size, cols, rows, pads):
    wipe()
    spec = pb.SPECS[size]
    coll = pb.create_perfboard(size=size, thickness=THICKNESS)
    board = find(coll, size)

    assert board is not None, "%s: 没生成板身" % size
    bb = [board.matrix_world @ Vector(c) for c in board.bound_box]
    dims = (max(v.x for v in bb) - min(v.x for v in bb),
            max(v.y for v in bb) - min(v.y for v in bb),
            max(v.z for v in bb) - min(v.z for v in bb))
    slab = pb.board_depth(THICKNESS, pb.COPPER_H)
    for got, want, label in ((dims[0], spec.W, "宽"), (dims[1], spec.H, "高"),
                             (dims[2], slab, "板身厚度")):
        assert abs(got - want) < TOL, "%s: %s %.3f != %.3f" % (size, label, got, want)

    # 总厚（板身 + 正反面铜箔）必须还是 1.6，铜箔要凸出板面
    zs = []
    for obj in coll.objects:
        if obj.type != 'MESH':
            continue
        zs += [(obj.matrix_world @ Vector(c)).z for c in obj.bound_box]
    total = max(zs) - min(zs)
    assert abs(total - THICKNESS) < TOL, "%s: 总厚 %.3f != %.3f" % (size, total, THICKNESS)
    copper_obj = find(coll, "Copper")
    cbb = [(copper_obj.matrix_world @ Vector(c)).z for c in copper_obj.bound_box]
    assert max(cbb) - max(v.z for v in bb) > 0.02, "%s: 铜箔没凸出板面" % size
    assert min(v.z for v in bb) - min(cbb) > 0.02, "%s: 反面铜箔没凸出板面" % size

    inv = board.matrix_world.inverted()

    def hit(x, y):
        origin = inv @ Vector((x - spec.W / 2.0, y - spec.H / 2.0, 5.0))
        return board.ray_cast(origin, Vector((0, 0, -1)))[0]

    open_ok = 0
    for c in range(cols):
        for r in range(rows):
            if not hit(*spec.hole_xy(c, r)):
                open_ok += 1
    assert open_ok == cols * rows, "%s: 只有 %d/%d 个孔是通的" % (
        size, open_ok, cols * rows)

    solid_ok = 0
    total = 0
    for c in range(cols - 1):
        for r in range(rows - 1):
            x, y = spec.hole_xy(c, r)
            total += 1
            if hit(x + spec.pitch / 2.0, y + spec.pitch / 2.0):
                solid_ok += 1
    assert solid_ok == total, "%s: 孔间空洞 %d/%d" % (size, total - solid_ok, total)

    copper = find(coll, "Copper")
    silk = find(coll, "Silk")
    assert copper is not None and len(copper.data.vertices) > 0, "%s: 铜箔是空的" % size
    assert silk is not None and len(silk.data.vertices) > 0, "%s: 丝印是空的" % size

    # 丝印位置：数字在下边、字母在左边、尺寸文字在顶边且水平
    labels = spec.silk_labels()
    bottom = [l for l in labels if l[0].isdigit()]
    letters = [l for l in labels if len(l[0]) == 1 and l[0].isalpha()]
    sizes_txt = [l for l in labels if l[0].endswith("mm")]
    assert len(bottom) == cols and len(letters) == rows and len(sizes_txt) == 1
    assert all(l[2] < 0 and l[3] == 90.0 for l in bottom), "%s: 数字不在下边" % size
    assert all(l[1] < 0 and l[3] == 90.0 for l in letters), "%s: 字母不在左边" % size
    size_label = sizes_txt[0]
    assert size_label[2] > 0 and size_label[3] == 0.0, "%s: 尺寸文字不在顶边/不是水平" % size
    assert size_label[0] == "%d*%dmm" % (int(round(spec.H)), int(round(spec.W))), \
        "%s: 尺寸文字写成了 %s" % (size, size_label[0])

    print("  [ok] %-6s %5.2f x %5.2f x %.2f mm | %d 孔全通 | 板身 %d 面 | 铜箔 %d 点 | 丝印 %d 点"
          % (size, dims[0], dims[1], dims[2], open_ok,
             len(board.data.polygons), len(copper.data.vertices),
             len(silk.data.vertices)))
    return coll


def main():
    pb.register()
    print("perfboard self-check")
    for size, cols, rows, pads in pb.PERFBOARD_SIZES:
        check(size, cols, rows, pads)

    # 关掉铜箔/丝印：只剩板身
    wipe()
    bare = pb.create_perfboard(size="60x40", rings=False, pads=False, silk=False)
    names = sorted(o.name for o in bare.objects)
    assert names == ["Perfboard_60x40"], "只生成板身时多出了对象: %s" % names
    print("  [ok] 关掉铜箔/丝印 -> %s" % names)

    pb.unregister()
    print("全部通过")


if __name__ == "__main__":
    main()
