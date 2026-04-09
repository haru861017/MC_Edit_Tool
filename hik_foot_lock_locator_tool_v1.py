# -*- coding: utf-8 -*-
"""
HIK Foot Lock Locator Tool (Prototype)
-------------------------------------
Maya Script Editor でそのまま実行できる試作版です。

今回の構成
- 元オブジェクトは親子化しない
- 元オブジェクトは Adjust_LOC に parentConstraint
- 上流は Follow_GRP で受ける
- Base_LOC を 1 段追加して、元アニメ再現と補正を分離
- 補正は Adjust_LOC.translate にだけ入れる

内部構成
    [orig parent]
        └─ parentConstraint → [Follow_GRP]
                                   └─ [Base_LOC]
                                         └─ [Adjust_LOC]
    [Adjust_LOC]
        └─ parentConstraint → [Original Object]

注意
- 試作版です
- 接地判定は高さベースです
- 補正は translate 中心です
- Bake は Adjust_LOC の補正値を新規 animLayer に移す方式です
"""

from __future__ import annotations

import math
import maya.cmds as cmds
import maya.api.OpenMaya as om

WINDOW_NAME = "hikFootLockLocatorToolWindow"
WINDOW_TITLE = "HIK Foot Lock Locator Tool"

STATE = {
    "targets": [],
    "setups": {},   # original object -> setup dict
    "ui": {},
}


def _log(msg):
    print("[HFL] {}".format(msg))


def _warning(msg):
    cmds.warning("[HFL] {}".format(msg))


def _exists(node):
    return bool(node) and cmds.objExists(node)


def _short_name(node):
    return node.split("|")[-1]


def _clean_name(node):
    return _short_name(node).replace(":", "_")


def _unique_name(base):
    if not cmds.objExists(base):
        return base
    index = 1
    while True:
        cand = "{}_{:02d}".format(base, index)
        if not cmds.objExists(cand):
            return cand
        index += 1


def _get_playback_range():
    start = int(cmds.playbackOptions(q=True, min=True))
    end = int(cmds.playbackOptions(q=True, max=True))
    return start, end


def _get_world_trs(node):
    matrix = cmds.xform(node, q=True, ws=True, m=True)
    m = om.MMatrix(matrix)
    tm = om.MTransformationMatrix(m)
    t = tm.translation(om.MSpace.kWorld)
    r = tm.rotation(asQuaternion=False)
    return (t.x, t.y, t.z), (math.degrees(r.x), math.degrees(r.y), math.degrees(r.z))


def _set_world_trs(node, translation, rotation):
    cmds.xform(node, ws=True, t=translation)
    cmds.xform(node, ws=True, ro=rotation)


def _matrix_from_attr(node_attr):
    values = cmds.getAttr(node_attr)
    if isinstance(values, (list, tuple)) and len(values) == 1 and isinstance(values[0], (list, tuple)):
        values = values[0]
    return om.MMatrix(values)


def _world_to_local_delta(parent_node, world_from, world_to):
    """
    parent_node のローカル空間で、world_from -> world_to の差分を返す
    """
    inv_m = _matrix_from_attr(parent_node + ".worldInverseMatrix[0]")
    p_from = om.MPoint(world_from[0], world_from[1], world_from[2]) * inv_m
    p_to = om.MPoint(world_to[0], world_to[1], world_to[2]) * inv_m
    delta = p_to - p_from
    return delta.x, delta.y, delta.z


def _ensure_anim_layer(name):
    if cmds.objExists(name):
        return name
    return cmds.animLayer(name)


def _select_registered_targets():
    items = [x for x in STATE["targets"] if _exists(x)]
    STATE["targets"] = items
    if STATE["ui"].get("target_list"):
        cmds.textScrollList(STATE["ui"]["target_list"], e=True, removeAll=True)
        if items:
            cmds.textScrollList(STATE["ui"]["target_list"], e=True, append=items)
    return items


def register_selected_objects(*_):
    sels = cmds.ls(sl=True, long=True, type="transform") or []
    if not sels:
        _warning("transform を選択してください。")
        return

    STATE["targets"] = sels
    cmds.textScrollList(STATE["ui"]["target_list"], e=True, removeAll=True)
    cmds.textScrollList(STATE["ui"]["target_list"], e=True, append=sels)
    _log("Registered: {}".format(", ".join(sels)))


def clear_registered_objects(*_):
    STATE["targets"] = []
    cmds.textScrollList(STATE["ui"]["target_list"], e=True, removeAll=True)


def _sample_world_animation(node, start, end):
    samples = []
    current = cmds.currentTime(q=True)
    try:
        for frame in range(start, end + 1):
            cmds.currentTime(frame, e=True, update=True)
            t, r = _get_world_trs(node)
            samples.append((frame, t, r))
    finally:
        cmds.currentTime(current, e=True, update=True)
    return samples


def _apply_samples_to_node_world(node, samples, key_translate=True, key_rotate=True):
    current = cmds.currentTime(q=True)
    try:
        for frame, t, r in samples:
            cmds.currentTime(frame, e=True, update=True)
            _set_world_trs(node, t, r)
            if key_translate:
                cmds.setKeyframe(node, at="translate", t=frame)
            if key_rotate:
                cmds.setKeyframe(node, at="rotate", t=frame)
    finally:
        cmds.currentTime(current, e=True, update=True)


def _get_or_create_setup(obj):
    if obj in STATE["setups"]:
        setup = STATE["setups"][obj]
        if all(_exists(setup.get(k)) for k in ("follow_grp", "base_loc", "adjust_loc", "constraint")):
            return setup
    return None


def setup_selected(*_):
    targets = _select_registered_targets()
    if not targets:
        _warning("登録対象がありません。")
        return

    start, end = _get_playback_range()

    for obj in targets:
        if _get_or_create_setup(obj):
            _log("Skip already setup: {}".format(obj))
            continue

        if not _exists(obj):
            continue

        samples = _sample_world_animation(obj, start, end)

        clean = _clean_name(obj)
        follow_grp = cmds.createNode("transform", n=_unique_name(clean + "__HFL_Follow_GRP"))
        base_loc = cmds.spaceLocator(n=_unique_name(clean + "__HFL_Base_LOC"))[0]
        adjust_loc = cmds.spaceLocator(n=_unique_name(clean + "__HFL_Adjust_LOC"))[0]

        # 初期位置合わせ
        t0, r0 = samples[0][1], samples[0][2]
        _set_world_trs(follow_grp, t0, r0)
        _set_world_trs(base_loc, t0, r0)
        _set_world_trs(adjust_loc, t0, r0)

        # helper 側のみ階層化
        cmds.parent(base_loc, follow_grp)
        cmds.parent(adjust_loc, base_loc)

        # 上流追従
        parents = cmds.listRelatives(obj, p=True, fullPath=True) or []
        follow_constraint = None
        if parents:
            follow_constraint = cmds.parentConstraint(parents[0], follow_grp, mo=False)[0]

        # Base_LOC に元アニメを焼く
        _apply_samples_to_node_world(base_loc, samples, key_translate=True, key_rotate=True)

        # Adjust_LOC は 0 にしておく
        for attr in ("tx", "ty", "tz", "rx", "ry", "rz"):
            cmds.setAttr(adjust_loc + "." + attr, 0)

        # 元オブジェクトは親子化しない / Adjust_LOC へ parentConstraint
        obj_constraint = cmds.parentConstraint(adjust_loc, obj, mo=False)[0]

        # 管理用 attr
        if not cmds.attributeQuery("hflOriginalObject", n=adjust_loc, exists=True):
            cmds.addAttr(adjust_loc, ln="hflOriginalObject", dt="string")
        cmds.setAttr(adjust_loc + ".hflOriginalObject", obj, type="string")

        STATE["setups"][obj] = {
            "object": obj,
            "follow_grp": follow_grp,
            "base_loc": base_loc,
            "adjust_loc": adjust_loc,
            "constraint": obj_constraint,
            "follow_constraint": follow_constraint,
            "orig_parent": parents[0] if parents else None,
        }

        _log("Setup done: {}".format(obj))

    _refresh_setup_info()


def _refresh_setup_info():
    if not STATE["ui"].get("setup_list"):
        return
    lines = []
    for obj, setup in list(STATE["setups"].items()):
        if not _exists(obj):
            continue
        lines.append("{}  ->  {}".format(_short_name(obj), _short_name(setup["adjust_loc"])))
    cmds.textScrollList(STATE["ui"]["setup_list"], e=True, removeAll=True)
    if lines:
        cmds.textScrollList(STATE["ui"]["setup_list"], e=True, append=lines)


def select_adjust_locators(*_):
    locs = []
    for setup in STATE["setups"].values():
        loc = setup.get("adjust_loc")
        if _exists(loc):
            locs.append(loc)
    if locs:
        cmds.select(locs, r=True)
        _log("Selected Adjust_LOC(s).")
    else:
        _warning("Adjust_LOC がありません。")


def _get_slider_value(name):
    return cmds.floatSliderGrp(STATE["ui"][name], q=True, v=True)


def _compute_preview_for_setup(setup, floor_y, contact_start, contact_release, lock_strength):
    base_loc = setup["base_loc"]
    adjust_loc = setup["adjust_loc"]
    start, end = _get_playback_range()

    current = cmds.currentTime(q=True)

    try:
        cmds.cutKey(adjust_loc, at=["tx", "ty", "tz"], t=(start, end), clear=True)
        cmds.setAttr(adjust_loc + ".tx", 0)
        cmds.setAttr(adjust_loc + ".ty", 0)
        cmds.setAttr(adjust_loc + ".tz", 0)

        in_contact = False
        anchor_world = None

        for frame in range(start, end + 1):
            cmds.currentTime(frame, e=True, update=True)
            base_pos, _ = _get_world_trs(base_loc)
            x, y, z = base_pos

            if not in_contact:
                if y <= (floor_y + contact_start):
                    in_contact = True
                    anchor_world = (x, y, z)
            else:
                if y > (floor_y + contact_release):
                    in_contact = False
                    anchor_world = None

            tx = tz = 0.0

            if in_contact and anchor_world is not None:
                max_h = max(contact_start, 1e-6)
                normalized = max(0.0, min(1.0, (y - floor_y) / max_h))
                falloff = 1.0 - normalized
                effective = lock_strength * falloff

                world_from = (x, y, z)
                world_to = (anchor_world[0], y, anchor_world[2])
                local_dx, _, local_dz = _world_to_local_delta(base_loc, world_from, world_to)

                tx = local_dx * effective
                tz = local_dz * effective

            cmds.setAttr(adjust_loc + ".tx", tx)
            cmds.setAttr(adjust_loc + ".tz", tz)
            cmds.setKeyframe(adjust_loc, at="translateX", t=frame)
            cmds.setKeyframe(adjust_loc, at="translateZ", t=frame)

    finally:
        cmds.currentTime(current, e=True, update=True)


def preview_update(*_):
    if not STATE["setups"]:
        _warning("Setup がありません。")
        return

    floor_y = _get_slider_value("floor_y")
    contact_start = _get_slider_value("contact_start")
    contact_release = _get_slider_value("contact_release")
    lock_strength = _get_slider_value("lock_strength")

    if contact_release < contact_start:
        contact_release = contact_start
        cmds.floatSliderGrp(STATE["ui"]["contact_release"], e=True, v=contact_release)

    for obj, setup in list(STATE["setups"].items()):
        if not (_exists(obj) and _exists(setup["base_loc"]) and _exists(setup["adjust_loc"])):
            continue
        _compute_preview_for_setup(setup, floor_y, contact_start, contact_release, lock_strength)

    _log("Preview updated.")


def reset_preview(*_):
    start, end = _get_playback_range()
    for setup in STATE["setups"].values():
        adjust_loc = setup.get("adjust_loc")
        if not _exists(adjust_loc):
            continue
        cmds.cutKey(adjust_loc, at=["tx", "ty", "tz"], t=(start, end), clear=True)
        cmds.setAttr(adjust_loc + ".tx", 0)
        cmds.setAttr(adjust_loc + ".ty", 0)
        cmds.setAttr(adjust_loc + ".tz", 0)
    _log("Preview reset.")


def bake_to_new_layer(*_):
    if not STATE["setups"]:
        _warning("Setup がありません。")
        return

    start, end = _get_playback_range()
    layer = _ensure_anim_layer(_unique_name("HFL_Bake_LYR"))

    samples_per_loc = {}
    current = cmds.currentTime(q=True)
    try:
        for setup in STATE["setups"].values():
            adjust_loc = setup["adjust_loc"]
            if not _exists(adjust_loc):
                continue
            values = []
            for frame in range(start, end + 1):
                cmds.currentTime(frame, e=True, update=True)
                tx = cmds.getAttr(adjust_loc + ".tx")
                ty = cmds.getAttr(adjust_loc + ".ty")
                tz = cmds.getAttr(adjust_loc + ".tz")
                values.append((frame, tx, ty, tz))
            samples_per_loc[adjust_loc] = values
    finally:
        cmds.currentTime(current, e=True, update=True)

    for adjust_loc in samples_per_loc.keys():
        cmds.cutKey(adjust_loc, at=["tx", "ty", "tz"], t=(start, end), clear=True)
        cmds.setAttr(adjust_loc + ".tx", 0)
        cmds.setAttr(adjust_loc + ".ty", 0)
        cmds.setAttr(adjust_loc + ".tz", 0)

    locs = list(samples_per_loc.keys())
    if locs:
        cmds.select(locs, r=True)
        cmds.animLayer(layer, e=True, addSelectedObjects=True)

    current = cmds.currentTime(q=True)
    try:
        for adjust_loc, values in samples_per_loc.items():
            for frame, tx, ty, tz in values:
                cmds.currentTime(frame, e=True, update=True)
                cmds.setKeyframe(adjust_loc, at="translateX", v=tx, t=frame, animLayer=layer)
                cmds.setKeyframe(adjust_loc, at="translateY", v=ty, t=frame, animLayer=layer)
                cmds.setKeyframe(adjust_loc, at="translateZ", v=tz, t=frame, animLayer=layer)
    finally:
        cmds.currentTime(current, e=True, update=True)

    _log("Baked to new layer: {}".format(layer))


def remove_setup_nodes(*_):
    """
    試作版のため、helper 削除だけ行います。
    元オブジェクト側に生成された pairBlend 等までは整理しません。
    """
    for obj, setup in list(STATE["setups"].items()):
        nodes = [setup.get("constraint"), setup.get("follow_constraint"), setup.get("follow_grp")]
        for node in nodes:
            if _exists(node):
                try:
                    cmds.delete(node)
                except Exception:
                    pass
    STATE["setups"].clear()
    _refresh_setup_info()
    _log("Setup helper nodes removed.")
    _warning("試作版のため、元オブジェクト側の pairBlend 等は自動整理していません。")


def build_ui():
    if cmds.window(WINDOW_NAME, exists=True):
        cmds.deleteUI(WINDOW_NAME)

    window = cmds.window(WINDOW_NAME, title=WINDOW_TITLE, sizeable=False, widthHeight=(420, 520))
    cmds.columnLayout(adj=True, rs=6)

    cmds.frameLayout(label="Target", collapsable=False, mw=8, mh=8)
    cmds.columnLayout(adj=True, rs=4)
    STATE["ui"]["target_list"] = cmds.textScrollList(numberOfRows=6, allowMultiSelection=True)
    cmds.rowLayout(numberOfColumns=2, adjustableColumn=2, columnWidth2=(160, 160))
    cmds.button(label="Register Selected", c=register_selected_objects, h=28)
    cmds.button(label="Clear", c=clear_registered_objects, h=28)
    cmds.setParent("..")
    cmds.setParent("..")
    cmds.setParent("..")

    cmds.frameLayout(label="Setup", collapsable=False, mw=8, mh=8)
    cmds.columnLayout(adj=True, rs=4)
    cmds.button(label="Setup", c=setup_selected, h=30)
    cmds.button(label="Select Adjust_LOC", c=select_adjust_locators, h=28)
    STATE["ui"]["setup_list"] = cmds.textScrollList(numberOfRows=6, allowMultiSelection=False)
    cmds.setParent("..")
    cmds.setParent("..")

    cmds.frameLayout(label="Preview", collapsable=False, mw=8, mh=8)
    cmds.columnLayout(adj=True, rs=2)

    STATE["ui"]["floor_y"] = cmds.floatSliderGrp(
        label="Floor Y",
        field=True,
        minValue=-1000.0, maxValue=1000.0,
        fieldMinValue=-100000.0, fieldMaxValue=100000.0,
        value=0.0,
        dragCommand=preview_update,
        changeCommand=preview_update,
    )
    STATE["ui"]["contact_start"] = cmds.floatSliderGrp(
        label="Contact Start",
        field=True,
        minValue=0.0, maxValue=20.0,
        fieldMinValue=0.0, fieldMaxValue=1000.0,
        value=2.0,
        dragCommand=preview_update,
        changeCommand=preview_update,
    )
    STATE["ui"]["contact_release"] = cmds.floatSliderGrp(
        label="Contact Release",
        field=True,
        minValue=0.0, maxValue=30.0,
        fieldMinValue=0.0, fieldMaxValue=1000.0,
        value=4.0,
        dragCommand=preview_update,
        changeCommand=preview_update,
    )
    STATE["ui"]["lock_strength"] = cmds.floatSliderGrp(
        label="Lock Strength",
        field=True,
        minValue=0.0, maxValue=1.0,
        fieldMinValue=0.0, fieldMaxValue=10.0,
        value=1.0,
        dragCommand=preview_update,
        changeCommand=preview_update,
    )

    cmds.rowLayout(numberOfColumns=2, adjustableColumn=2, columnWidth2=(160, 160))
    cmds.button(label="Preview Update", c=preview_update, h=30)
    cmds.button(label="Reset Preview", c=reset_preview, h=30)
    cmds.setParent("..")
    cmds.setParent("..")
    cmds.setParent("..")

    cmds.frameLayout(label="Bake / Cleanup", collapsable=False, mw=8, mh=8)
    cmds.columnLayout(adj=True, rs=4)
    cmds.button(label="Bake To New Layer", c=bake_to_new_layer, h=30)
    cmds.button(label="Remove Setup Nodes", c=remove_setup_nodes, h=28)
    cmds.setParent("..")
    cmds.setParent("..")

    cmds.showWindow(window)


build_ui()
