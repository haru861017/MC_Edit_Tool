# -*- coding: utf-8 -*-
"""
Maya Animation Compact Tools

既存の統合UIに、Graph Editor 用の「0地点処理」タブを追加した版です。

タブ構成:
1) 基準キー以外を削除（選択レイヤー）
2) キーギャップを詰める
3) 端キー整理 / 接線コピー
4) 現在位置ベイク
5) 0地点処理

実行環境:
- Autodesk Maya / Script Editor
"""

from __future__ import print_function, unicode_literals

import traceback
from bisect import bisect_right

import maya.cmds as cmds
import maya.mel as mel

WINDOW_NAME = "mayaAnimCompactToolsWin"
WINDOW_TITLE = "Maya Animation Compact Tools"
STATUS_TEXT = "mact_status_text"
TAB_LAYOUT = "mact_tab_layout"
TRIM_FIELD = "mact_trim_keep_offset_field"
TRIM_FLAT_CHECK = "mact_trim_flat_checkbox"
BAKE_SAMPLE_FIELD = "mact_bake_sample_field"
GRAPH_ZERO_INDEX_FIELD = "mact_graph_zero_index_field"
ANIM_CURVE_TYPES = [
    "animCurveTA", "animCurveTL", "animCurveTT", "animCurveTU",
    "animCurveUA", "animCurveUL", "animCurveUT", "animCurveUU",
]


# =========================================================
# 共通UI
# =========================================================

def _set_status(message):
    try:
        if cmds.text(STATUS_TEXT, exists=True):
            cmds.text(STATUS_TEXT, e=True, label=message)
    except Exception:
        pass
    print("[MayaAnimCompactTools] {}".format(message))


def _show_inview(message):
    try:
        cmds.inViewMessage(amg=message, pos="topCenter", fade=True)
    except Exception:
        pass


# =========================================================
# 1) 基準キー以外を削除（選択レイヤー）
# =========================================================

def mk_normalize_time_key(t, tol=1e-6):
    iv = int(round(t))
    if abs(t - iv) <= tol:
        return iv
    return round(float(t), 6)


def mk_get_selected_anim_layers_treeview():
    candidates = [
        "AnimLayerTabanimLayerEditor",
        "AnimLayerEditor",
    ]
    for control in candidates:
        if cmds.treeView(control, exists=True):
            items = cmds.treeView(control, q=True, selectItem=True) or []
            if items:
                return items
    return []


def mk_candidate_names(node_long):
    short = node_long.rsplit("|", 1)[-1]
    return [node_long, short]


def mk_is_base_animation_layer(layer):
    if not layer:
        return False
    low = layer.lower()
    return low in ("baseanimation", "baseanimationlayer")


def mk_get_layer_anim_curves(layer):
    curves = cmds.animLayer(layer, q=True, animCurves=True) or []
    seen = set()
    result = []
    for c in curves:
        if c not in seen:
            seen.add(c)
            result.append(c)
    return result


def mk_get_curve_owner_node(curve):
    outputs = cmds.listConnections(curve + ".output", s=False, d=True, p=True) or []
    if not outputs:
        return None
    plug = outputs[0]
    if "." not in plug:
        return None
    return plug.split(".", 1)[0]


def mk_build_node_to_curves_map(curves):
    mapping = {}
    for curve in curves:
        node = mk_get_curve_owner_node(curve)
        if not node:
            continue
        mapping.setdefault(node, []).append(curve)
    return mapping


def mk_find_curves_for_node_in_mapping(node_long, node_to_curves):
    for name in mk_candidate_names(node_long):
        if name in node_to_curves:
            return node_to_curves[name]
    return []


def mk_get_key_times_from_curves(curves):
    times = set()
    for curve in curves:
        curve_times = cmds.keyframe(curve, q=True, timeChange=True) or []
        for t in curve_times:
            times.add(mk_normalize_time_key(t))
    return sorted(times)


def mk_get_key_times_from_node_baseanimation(node_long):
    times = cmds.keyframe(node_long, q=True, timeChange=True) or []
    if not times:
        short = node_long.rsplit("|", 1)[-1]
        times = cmds.keyframe(short, q=True, timeChange=True) or []
    return sorted(set(mk_normalize_time_key(t) for t in times))


def mk_build_delete_ranges(times_to_delete):
    if not times_to_delete:
        return []

    vals = sorted(times_to_delete)
    ranges = []
    start = vals[0]
    prev = vals[0]

    for t in vals[1:]:
        if isinstance(prev, int) and isinstance(t, int) and t == prev + 1:
            prev = t
            continue
        ranges.append((start, prev))
        start = t
        prev = t

    ranges.append((start, prev))
    return ranges


def mk_cut_keys_not_in_reference_on_curves(curves, keep_times):
    deleted_count = 0

    for curve in curves:
        curve_times_raw = cmds.keyframe(curve, q=True, timeChange=True) or []
        if not curve_times_raw:
            continue

        curve_times = sorted(set(mk_normalize_time_key(t) for t in curve_times_raw))
        delete_times = [t for t in curve_times if t not in keep_times]
        if not delete_times:
            continue

        delete_ranges = mk_build_delete_ranges(delete_times)

        for start_t, end_t in delete_ranges:
            count_before = cmds.keyframe(curve, q=True, time=(start_t, end_t), keyframeCount=True) or 0
            if count_before > 0:
                cmds.cutKey(curve, time=(start_t, end_t), clear=True)
                deleted_count += count_before

    return deleted_count


def mk_cut_keys_not_in_reference_on_node_baseanimation(node_long, keep_times):
    node_times = mk_get_key_times_from_node_baseanimation(node_long)
    if not node_times:
        return 0

    delete_times = [t for t in node_times if t not in keep_times]
    if not delete_times:
        return 0

    delete_ranges = mk_build_delete_ranges(delete_times)
    deleted_count = 0

    for start_t, end_t in delete_ranges:
        count_before = cmds.keyframe(node_long, q=True, time=(start_t, end_t), keyframeCount=True) or 0
        if count_before <= 0:
            short = node_long.rsplit("|", 1)[-1]
            count_before = cmds.keyframe(short, q=True, time=(start_t, end_t), keyframeCount=True) or 0
            if count_before > 0:
                cmds.cutKey(short, time=(start_t, end_t), clear=True)
                deleted_count += count_before
        else:
            cmds.cutKey(node_long, time=(start_t, end_t), clear=True)
            deleted_count += count_before

    return deleted_count


def execute_match_keys_cut_only_layer(*_):
    selection = cmds.ls(sl=True, long=True) or []
    if len(selection) < 2:
        cmds.warning("2つ以上のオブジェクトを選択してから実行してください。")
        _set_status("基準キー以外を削除: 2つ以上選択してください。")
        return

    selected_layers = mk_get_selected_anim_layers_treeview()
    if not selected_layers:
        cmds.warning("Anim Layer Editor でレイヤを1つ選択してから実行してください。")
        _set_status("基準キー以外を削除: Anim Layer Editor のレイヤー選択が必要です。")
        return

    layer = selected_layers[0]
    ref_node_long = selection[0]
    target_nodes_long = selection[1:]

    node_to_curves = {}
    if not mk_is_base_animation_layer(layer):
        layer_curves = mk_get_layer_anim_curves(layer)
        if not layer_curves:
            cmds.warning(u"選択レイヤに animCurve がありません: {}".format(layer))
            _set_status(u"基準キー以外を削除: animCurve がありません。")
            return
        node_to_curves = mk_build_node_to_curves_map(layer_curves)

    if mk_is_base_animation_layer(layer):
        ref_times = set(mk_get_key_times_from_node_baseanimation(ref_node_long))
    else:
        ref_curves = mk_find_curves_for_node_in_mapping(ref_node_long, node_to_curves)
        if not ref_curves:
            cmds.warning(u"選択レイヤ '{}' に、基準オブジェクトのキーがありません: {}".format(layer, ref_node_long))
            _set_status(u"基準キー以外を削除: 基準オブジェクトにキーがありません。")
            return
        ref_times = set(mk_get_key_times_from_curves(ref_curves))

    if not ref_times:
        cmds.warning(u"選択レイヤ '{}' に、基準オブジェクトのキーがありません: {}".format(layer, ref_node_long))
        _set_status(u"基準キー以外を削除: 基準キーがありません。")
        return

    processed = 0
    skipped_no_layer_key = 0
    skipped_error = 0
    deleted_total = 0

    cmds.undoInfo(openChunk=True, chunkName="MACT_MatchKeysCutOnlyLayer")
    try:
        cmds.refresh(suspend=True)
        for node_long in target_nodes_long:
            try:
                if mk_is_base_animation_layer(layer):
                    node_times = mk_get_key_times_from_node_baseanimation(node_long)
                    if not node_times:
                        skipped_no_layer_key += 1
                        continue
                    deleted = mk_cut_keys_not_in_reference_on_node_baseanimation(node_long, ref_times)
                else:
                    curves = mk_find_curves_for_node_in_mapping(node_long, node_to_curves)
                    if not curves:
                        skipped_no_layer_key += 1
                        continue
                    deleted = mk_cut_keys_not_in_reference_on_curves(curves, ref_times)

                processed += 1
                deleted_total += deleted
            except Exception:
                skipped_error += 1
    finally:
        try:
            cmds.refresh(suspend=False)
        except Exception:
            pass
        cmds.undoInfo(closeChunk=True)

    msg = u"基準キー以外を削除 完了 / layer={} / 処理={} / 削除キー={} / レイヤーキーなし={} / エラー={}"
    msg = msg.format(layer, processed, deleted_total, skipped_no_layer_key, skipped_error)
    _set_status(msg)
    _show_inview(u"完了: 基準キー以外を削除 / 処理 <hl>{}</hl> / 削除 <hl>{}</hl>".format(processed, deleted_total))


# =========================================================
# 2) キーギャップを詰める
# =========================================================

def gap_get_playback_range():
    start = cmds.playbackOptions(q=True, min=True)
    end = cmds.playbackOptions(q=True, max=True)
    if start > end:
        start, end = end, start
    return start, end


def gap_to_int_if_whole(value, tol=1e-6):
    iv = int(round(value))
    if abs(value - iv) <= tol:
        return iv
    return None


def gap_get_integer_key_times(node, start, end):
    times = cmds.keyframe(node, q=True, time=(start, end), timeChange=True) or []
    out = set()
    for t in times:
        iv = gap_to_int_if_whole(t)
        if iv is not None and start <= iv <= end:
            out.add(iv)
    return sorted(out)


def gap_build_contiguous_segments(int_times):
    if not int_times:
        return []

    segments = []
    seg_start = int_times[0]
    prev = int_times[0]

    for t in int_times[1:]:
        if t == prev + 1:
            prev = t
            continue
        segments.append((seg_start, prev))
        seg_start = t
        prev = t

    segments.append((seg_start, prev))
    return segments


def gap_build_gap_plan_from_segments(segments):
    gaps = []
    if len(segments) <= 1:
        return gaps

    for i in range(len(segments) - 1):
        cur_start, cur_end = segments[i]
        next_start, _next_end = segments[i + 1]

        gap_start = cur_end + 1
        gap_end = next_start - 1

        if gap_end >= gap_start:
            gaps.append({
                "gap_start": gap_start,
                "gap_end": gap_end,
                "shift_from": next_start,
                "gap_size": (gap_end - gap_start + 1),
            })

    return gaps


def gap_get_node_max_key_time(node):
    times = cmds.keyframe(node, q=True, timeChange=True) or []
    if not times:
        return None
    return max(float(t) for t in times)


def gap_shift_keys_for_node_fill_all_gaps(node, gap_plan):
    moved_any = False
    node_max_time = gap_get_node_max_key_time(node)
    if node_max_time is None:
        return False

    for item in reversed(gap_plan):
        shift_from = item["shift_from"]
        gap_size = item["gap_size"]
        shift = -gap_size

        if node_max_time < shift_from:
            continue

        key_count = cmds.keyframe(node, q=True, time=(shift_from, node_max_time), keyframeCount=True) or 0
        if key_count <= 0:
            continue

        cmds.keyframe(
            node,
            e=True,
            iub=True,
            relative=True,
            time=(shift_from, node_max_time),
            timeChange=shift,
        )
        node_max_time += shift
        moved_any = True

    return moved_any


def execute_gap_closer(*_):
    selection = cmds.ls(sl=True, long=True) or []
    if not selection:
        cmds.warning("オブジェクトを選択してから実行してください。")
        _set_status("キーギャップを詰める: オブジェクト選択が必要です。")
        return

    base_node = selection[-1]
    start, end = gap_get_playback_range()

    base_times = gap_get_integer_key_times(base_node, start, end)
    if not base_times:
        cmds.warning(u"基準オブジェクトに、再生範囲内の整数フレームキーがありません: {}".format(base_node))
        _set_status(u"キーギャップを詰める: 基準キーがありません。")
        return

    segments = gap_build_contiguous_segments(base_times)
    if len(segments) <= 1:
        cmds.warning(u"基準オブジェクトに詰める隙間がありません: {}".format(base_node))
        _set_status(u"キーギャップを詰める: 詰める隙間がありません。")
        return

    gap_plan = gap_build_gap_plan_from_segments(segments)
    if not gap_plan:
        cmds.warning(u"基準オブジェクトに詰める隙間がありません: {}".format(base_node))
        _set_status(u"キーギャップを詰める: 詰める隙間がありません。")
        return

    moved_nodes = []
    skipped_nodes = []

    cmds.undoInfo(openChunk=True, chunkName="MACT_GapCloser")
    try:
        cmds.refresh(suspend=True)
        for node in selection:
            try:
                moved = gap_shift_keys_for_node_fill_all_gaps(node, gap_plan)
                if moved:
                    moved_nodes.append(node)
                else:
                    skipped_nodes.append(node)
            except Exception:
                skipped_nodes.append(node)
    finally:
        try:
            cmds.refresh(suspend=False)
        except Exception:
            pass
        cmds.undoInfo(closeChunk=True)

    msg = u"キーギャップを詰める 完了 / 基準={} / 移動={} / 未移動={}"
    msg = msg.format(base_node, len(moved_nodes), len(skipped_nodes))
    _set_status(msg)
    _show_inview(u"完了: キーギャップ詰め / 移動 <hl>{}</hl> / 未移動 <hl>{}</hl>".format(len(moved_nodes), len(skipped_nodes)))


# =========================================================
# 3) 端キー整理 / 接線コピー
# =========================================================

def edge_safe_int(value, default=10):
    try:
        return int(value)
    except Exception:
        return default


def edge_is_flat_option_enabled():
    try:
        return bool(cmds.checkBox(TRIM_FLAT_CHECK, q=True, v=True))
    except Exception:
        return False


def edge_get_playback_range():
    start = cmds.playbackOptions(q=True, minTime=True)
    end = cmds.playbackOptions(q=True, maxTime=True)
    if start > end:
        start, end = end, start
    return float(start), float(end)


def edge_list_selected_transforms():
    sel = cmds.ls(sl=True, long=True) or []
    if not sel:
        return []

    out = []
    seen = set()
    for node in sel:
        try:
            node_type = cmds.nodeType(node)
        except Exception:
            node_type = None

        if node_type in ("mesh", "nurbsCurve", "nurbsSurface", "camera", "locator"):
            parent = cmds.listRelatives(node, parent=True, fullPath=True) or []
            if parent:
                node = parent[0]
        if node not in seen:
            seen.add(node)
            out.append(node)
    return out


def edge_get_selected_anim_layer(selected_objects=None):
    layers = cmds.ls(type="animLayer") or []
    selected_layers = []
    for layer in layers:
        try:
            if cmds.animLayer(layer, q=True, selected=True):
                selected_layers.append(layer)
        except Exception:
            pass

    affected_layers = []
    if selected_objects:
        current_sel = cmds.ls(sl=True, long=True) or []
        try:
            cmds.select(selected_objects, r=True)
            affected_layers = cmds.animLayer(q=True, affectedLayers=True) or []
        except Exception:
            affected_layers = []
        finally:
            try:
                if current_sel:
                    cmds.select(current_sel, r=True)
                else:
                    cmds.select(clear=True)
            except Exception:
                pass

    if selected_layers and affected_layers:
        for layer in reversed(selected_layers):
            if layer in affected_layers:
                return layer

    if selected_layers:
        return selected_layers[-1]

    preferred = []
    for layer in layers:
        try:
            if cmds.animLayer(layer, q=True, preferred=True):
                preferred.append(layer)
        except Exception:
            pass

    if preferred and affected_layers:
        for layer in reversed(preferred):
            if layer in affected_layers:
                return layer

    if preferred:
        return preferred[-1]

    if affected_layers:
        non_root = []
        root = None
        try:
            root = cmds.animLayer(q=True, root=True)
        except Exception:
            root = None
        for layer in affected_layers:
            if layer != root:
                non_root.append(layer)
        if non_root:
            return non_root[-1]
        if root:
            return root

    try:
        root = cmds.animLayer(q=True, root=True)
        if root:
            return root
    except Exception:
        pass

    return None


def edge_list_keyable_scalar_plugs(node):
    attrs = []
    try:
        attrs = cmds.listAttr(node, keyable=True, scalar=True) or []
    except Exception:
        attrs = []

    plugs = []
    seen = set()
    for attr in attrs:
        plug = "{}.{}".format(node, attr)
        if plug in seen:
            continue
        seen.add(plug)
        plugs.append(plug)
    return plugs


def edge_normalize_curve_result(curve_result):
    if not curve_result:
        return None
    if isinstance(curve_result, (list, tuple)):
        for item in curve_result:
            if item and cmds.objExists(item):
                return item
        return None
    if isinstance(curve_result, str) and cmds.objExists(curve_result):
        return curve_result
    return None


def edge_find_curve_for_plug_on_layer(layer_name, plug):
    try:
        curve = cmds.animLayer(layer_name, q=True, findCurveForPlug=plug)
        return edge_normalize_curve_result(curve)
    except Exception:
        return None


def edge_is_anim_curve_node(node):
    try:
        node_type = cmds.nodeType(node)
    except Exception:
        return False
    return bool(node_type) and str(node_type).startswith("animCurve")


def edge_collect_upstream_anim_curves_for_plug(plug, max_depth=64):
    result = []
    seen_nodes = set()
    seen_plugs = set()
    stack = [(plug, 0)]

    while stack:
        current_plug, depth = stack.pop()
        if current_plug in seen_plugs:
            continue
        seen_plugs.add(current_plug)

        if depth > max_depth:
            continue

        try:
            src_plugs = cmds.listConnections(current_plug, s=True, d=False, plugs=True, connections=False) or []
        except Exception:
            src_plugs = []

        for src_plug in src_plugs:
            src_node = src_plug.split(".", 1)[0]
            if edge_is_anim_curve_node(src_node):
                if src_node not in seen_nodes and cmds.objExists(src_node):
                    seen_nodes.add(src_node)
                    result.append(src_node)
                continue
            stack.append((src_plug, depth + 1))

    return result


def edge_get_layer_anim_curves(layer_name):
    curves = []
    for flag in ("animCurves", "baseAnimCurves"):
        try:
            part = cmds.animLayer(layer_name, q=True, **{flag: True}) or []
            curves.extend(part)
        except Exception:
            pass

    out = []
    seen = set()
    for c in curves:
        if c and cmds.objExists(c) and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def edge_collect_descendant_plugs_to_selected_objects(anim_curve, selected_objects_set):
    result = set()
    stack = []
    visited_nodes = set()

    try:
        first = cmds.listConnections(anim_curve + ".output", s=False, d=True, plugs=True, connections=False) or []
    except Exception:
        first = []

    stack.extend(first)

    while stack:
        plug = stack.pop()
        if "." not in plug:
            continue
        node, _attr = plug.split(".", 1)

        if node in selected_objects_set:
            result.add(plug)
            continue

        if node in visited_nodes:
            continue
        visited_nodes.add(node)

        try:
            next_plugs = cmds.listConnections(plug, s=False, d=True, plugs=True, connections=False) or []
        except Exception:
            next_plugs = []
        for np in next_plugs:
            stack.append(np)

    return sorted(result)


def edge_filter_curves_for_selected_objects(layer_name, selected_objects):
    curve_to_plugs = {}
    all_plugs = []

    root_layer = None
    try:
        root_layer = cmds.animLayer(q=True, root=True)
    except Exception:
        root_layer = None

    is_base_layer = False
    if layer_name:
        layer_str = str(layer_name)
        is_base_layer = (layer_name == root_layer) or (layer_str.lower() == "baseanimation")

    for obj in selected_objects:
        for plug in edge_list_keyable_scalar_plugs(obj):
            all_plugs.append(plug)
            curve = edge_find_curve_for_plug_on_layer(layer_name, plug)
            if not curve:
                continue
            curve_to_plugs.setdefault(curve, [])
            curve_to_plugs[curve].append(plug)

    if curve_to_plugs:
        return sorted((curve, sorted(set(plugs))) for curve, plugs in curve_to_plugs.items())

    layer_curves = set(edge_get_layer_anim_curves(layer_name))
    if layer_curves:
        for plug in all_plugs:
            upstream_curves = edge_collect_upstream_anim_curves_for_plug(plug)
            for curve in upstream_curves:
                if curve not in layer_curves:
                    continue
                curve_to_plugs.setdefault(curve, [])
                curve_to_plugs[curve].append(plug)

    if curve_to_plugs:
        return sorted((curve, sorted(set(plugs))) for curve, plugs in curve_to_plugs.items())

    if is_base_layer:
        for plug in all_plugs:
            upstream_curves = edge_collect_upstream_anim_curves_for_plug(plug)
            for curve in upstream_curves:
                curve_to_plugs.setdefault(curve, [])
                curve_to_plugs[curve].append(plug)

    if curve_to_plugs:
        return sorted((curve, sorted(set(plugs))) for curve, plugs in curve_to_plugs.items())

    selected_objects_set = set(selected_objects)
    filtered = []
    for curve in edge_get_layer_anim_curves(layer_name):
        plugs = edge_collect_descendant_plugs_to_selected_objects(curve, selected_objects_set)
        if plugs:
            filtered.append((curve, plugs))
    return filtered


def edge_curve_key_times_in_range(curve, start, end):
    try:
        times = cmds.keyframe(curve, q=True, time=(start, end), timeChange=True) or []
        return [float(t) for t in times]
    except Exception:
        return []


def edge_find_edge_keys(curve, start, end):
    times = edge_curve_key_times_in_range(curve, start, end)
    if not times:
        return None, None
    mn = min(times)
    mx = max(times)
    return mn, mx


def edge_set_flat_tangent(curve, t):
    try:
        cmds.keyTangent(curve, e=True, time=(t, t), itt="flat", ott="flat")
        return True
    except Exception:
        return False


def edge_restore_normal_tangent_preserve_angles_bulk(edge_keys):
    if not edge_keys:
        return 0

    current_obj_sel = []
    try:
        current_obj_sel = cmds.ls(sl=True, long=True) or []
    except Exception:
        current_obj_sel = []

    applied = 0
    try:
        try:
            cmds.selectKey(clear=True)
        except Exception:
            pass

        first = True
        for curve, t in edge_keys:
            try:
                if first:
                    cmds.selectKey(curve, replace=True, time=(t, t))
                    first = False
                else:
                    cmds.selectKey(curve, add=True, time=(t, t))
                applied += 1
            except Exception:
                pass

        if applied <= 0:
            return 0

        for ge in ("graphEditor1FromOutliner", "graphEditor1GraphEd"):
            try:
                if cmds.control(ge, exists=True):
                    mel.eval('doKeyTangent "-lock on" %s noOptions;' % ge)
                    break
            except Exception:
                pass

        try:
            cmds.keyTangent(e=True, lock=True)
        except Exception:
            pass

        try:
            cmds.keyTangent(e=True, weightLock=True)
        except Exception:
            pass

        try:
            mel.eval('doUpdateTangentFeedback;')
        except Exception:
            pass

        return applied
    except Exception:
        return 0
    finally:
        try:
            cmds.selectKey(clear=True)
        except Exception:
            pass
        try:
            if current_obj_sel:
                cmds.select(current_obj_sel, r=True)
            else:
                cmds.select(clear=True)
        except Exception:
            pass


def edge_set_all_keys_fixed_in_range(curve, start, end):
    try:
        count = cmds.keyframe(curve, q=True, time=(start, end), keyframeCount=True) or 0
    except Exception:
        count = 0

    if count <= 0:
        return 0

    try:
        cmds.keyTangent(curve, e=True, time=(start, end), itt="fixed", ott="fixed")
        return int(count)
    except Exception:
        return 0


def edge_delete_outer_band_keys(curve, start, end, keep_offset):
    if keep_offset <= 0:
        return 0

    keep_start = start + keep_offset
    keep_end = end - keep_offset
    deleted_total = 0

    left_times = [t for t in edge_curve_key_times_in_range(curve, start, keep_start) if start < t < keep_start]
    if left_times:
        try:
            cmds.cutKey(curve, time=(min(left_times), max(left_times)), clear=True)
            deleted_total += len(left_times)
        except Exception:
            pass

    right_times = [t for t in edge_curve_key_times_in_range(curve, keep_end, end) if keep_end < t < end]
    if right_times:
        try:
            cmds.cutKey(curve, time=(min(right_times), max(right_times)), clear=True)
            deleted_total += len(right_times)
        except Exception:
            pass

    return deleted_total


def edge_copy_tangent_angles(source_curve, source_time, target_curve, target_time):
    try:
        in_angles = cmds.keyTangent(source_curve, q=True, time=(source_time, source_time), inAngle=True) or []
        out_angles = cmds.keyTangent(source_curve, q=True, time=(source_time, source_time), outAngle=True) or []
        if not in_angles and not out_angles:
            return False

        kwargs = {
            "e": True,
            "time": (target_time, target_time),
            "lock": False,
        }
        if in_angles:
            kwargs["inAngle"] = in_angles[0]
        if out_angles:
            kwargs["outAngle"] = out_angles[0]
        cmds.keyTangent(target_curve, **kwargs)
        return True
    except Exception:
        return False


def edge_validate_context():
    selected_objects = edge_list_selected_transforms()
    if not selected_objects:
        cmds.warning("オブジェクトを選択してください。")
        return None, None, None, None

    layer = edge_get_selected_anim_layer(selected_objects)
    if not layer:
        cmds.warning("選択中のアニメーションレイヤーを取得できませんでした。")
        return None, None, None, None

    start, end = edge_get_playback_range()
    return selected_objects, layer, start, end


def execute_trim_delete(*_):
    try:
        keep_offset = edge_safe_int(cmds.intField(TRIM_FIELD, q=True, v=True), 10)
        if keep_offset < 0:
            keep_offset = 0

        selected_objects, layer, start, end = edge_validate_context()
        if not selected_objects:
            _set_status("端キー整理: オブジェクト選択が必要です。")
            return

        curve_infos = edge_filter_curves_for_selected_objects(layer, selected_objects)
        if not curve_infos:
            try:
                affected = cmds.animLayer(q=True, affectedLayers=True) or []
            except Exception:
                affected = []
            print("[DEBUG] selected_objects={}".format(selected_objects))
            print("[DEBUG] selected_layer={}".format(layer))
            print("[DEBUG] affected_layers={}".format(affected))
            cmds.warning("選択オブジェクトに対して、選択中レイヤー上のアニメーションカーブが見つかりません。Script Editor の DEBUG を確認してください。")
            _set_status("端キー整理: 対象カーブが見つかりません。")
            return

        fixed_count = 0
        deleted_total = 0
        flat_count = 0
        flat_enabled = edge_is_flat_option_enabled()
        edge_keys_to_restore = []

        cmds.waitCursor(state=True)
        cmds.undoInfo(openChunk=True, chunkName="MACT_TrimDelete")
        try:
            try:
                cmds.refresh(suspend=True)
            except Exception:
                pass

            for curve, _plugs in curve_infos:
                fixed_count += edge_set_all_keys_fixed_in_range(curve, start, end)
                deleted_total += edge_delete_outer_band_keys(curve, start, end, keep_offset)

                min_key, max_key = edge_find_edge_keys(curve, start, end)

                if flat_enabled:
                    if min_key is not None:
                        if edge_set_flat_tangent(curve, min_key):
                            flat_count += 1
                    if max_key is not None and max_key != min_key:
                        if edge_set_flat_tangent(curve, max_key):
                            flat_count += 1

                if min_key is not None:
                    edge_keys_to_restore.append((curve, min_key))
                if max_key is not None and max_key != min_key:
                    edge_keys_to_restore.append((curve, max_key))

            edge_restore_normal_tangent_preserve_angles_bulk(edge_keys_to_restore)
        finally:
            try:
                cmds.refresh(suspend=False)
                cmds.refresh(force=True)
            except Exception:
                pass
            cmds.undoInfo(closeChunk=True)
            cmds.waitCursor(state=False)

        msg = u"端キー整理 完了 / layer={} / Fixed={} / 削除={} / Flat={}"
        msg = msg.format(layer, fixed_count, deleted_total, flat_count)
        _set_status(msg)
        _show_inview((u"完了: Fixed <hl>{}</hl> / 削除 <hl>{}</hl> / Flat <hl>{}</hl>"
                     .format(fixed_count, deleted_total, flat_count)))

    except Exception:
        traceback.print_exc()
        cmds.warning("実行中にエラーが発生しました。Script Editor を確認してください。")
        _set_status("端キー整理: エラーが発生しました。Script Editor を確認してください。")


def copy_min_to_max(*_):
    edge_copy_edge_tangent(direction="min_to_max")


def copy_max_to_min(*_):
    edge_copy_edge_tangent(direction="max_to_min")


def edge_copy_edge_tangent(direction="min_to_max"):
    try:
        selected_objects, layer, start, end = edge_validate_context()
        if not selected_objects:
            _set_status("接線コピー: オブジェクト選択が必要です。")
            return

        curve_infos = edge_filter_curves_for_selected_objects(layer, selected_objects)
        if not curve_infos:
            try:
                affected = cmds.animLayer(q=True, affectedLayers=True) or []
            except Exception:
                affected = []
            print("[DEBUG] selected_objects={}".format(selected_objects))
            print("[DEBUG] selected_layer={}".format(layer))
            print("[DEBUG] affected_layers={}".format(affected))
            cmds.warning("選択オブジェクトに対して、選択中レイヤー上のアニメーションカーブが見つかりません。Script Editor の DEBUG を確認してください。")
            _set_status("接線コピー: 対象カーブが見つかりません。")
            return

        copied = 0
        fixed_count = 0

        cmds.undoInfo(openChunk=True, chunkName="MACT_CopyTangent")
        try:
            for curve, _plugs in curve_infos:
                fixed_count += edge_set_all_keys_fixed_in_range(curve, start, end)

                min_key, max_key = edge_find_edge_keys(curve, start, end)
                if min_key is None or max_key is None or min_key == max_key:
                    continue

                if direction == "min_to_max":
                    target_time = max_key
                    ok = edge_copy_tangent_angles(curve, min_key, curve, target_time)
                else:
                    target_time = min_key
                    ok = edge_copy_tangent_angles(curve, max_key, curve, target_time)

                if ok:
                    copied += 1
        finally:
            cmds.undoInfo(closeChunk=True)

        if direction == "min_to_max":
            label = u"最小接線 → 最大接線"
        else:
            label = u"最大接線 → 最小接線"

        msg = u"{} 完了 / layer={} / Fixed={} / 対象カーブ={}"
        msg = msg.format(label, layer, fixed_count, copied)
        _set_status(msg)
        _show_inview(u"完了: {} / Fixed <hl>{}</hl> / 対象 <hl>{}</hl>".format(label, fixed_count, copied))

    except Exception:
        traceback.print_exc()
        cmds.warning("接線コピー中にエラーが発生しました。Script Editor を確認してください。")
        _set_status("接線コピー: エラーが発生しました。")


# =========================================================
# 4) 現在位置ベイク
# =========================================================

def bake_sample_by_from_ui():
    value = 1.0
    try:
        if cmds.floatField(BAKE_SAMPLE_FIELD, exists=True):
            value = cmds.floatField(BAKE_SAMPLE_FIELD, q=True, value=True)
    except Exception:
        value = 1.0
    if value <= 0:
        value = 1.0
    return float(value)


def bake_get_current_time():
    return float(cmds.currentTime(q=True))


def bake_get_all_anim_curves():
    curves = []
    seen = set()
    for curve_type in ANIM_CURVE_TYPES:
        found = cmds.ls(type=curve_type) or []
        for curve in found:
            if curve not in seen:
                seen.add(curve)
                curves.append(curve)
    return curves


def bake_get_curve_times(curve):
    times = cmds.keyframe(curve, q=True, timeChange=True) or []
    if not times:
        return []
    return sorted(set(float(t) for t in times))


def bake_find_interval_around_current(times, current_time):
    if len(times) < 2:
        return None

    idx = bisect_right(times, current_time)
    if idx <= 0 or idx >= len(times):
        return None

    start = times[idx - 1]
    end = times[idx]
    if end <= start:
        return None
    return start, end


def bake_get_driven_plug(curve):
    plugs = cmds.listConnections(curve + ".output", s=False, d=True, plugs=True) or []
    if not plugs:
        return None
    return plugs[0]


def execute_current_time_interval_bake(*_):
    curves = bake_get_all_anim_curves()
    if not curves:
        cmds.warning("シーン内にアニメーションカーブが見つかりません。")
        _set_status("現在位置ベイク: シーン内にアニメーションカーブがありません。")
        return

    current_time = bake_get_current_time()
    sample_by = bake_sample_by_from_ui()

    interval_to_plugs = {}
    skipped = 0

    cmds.waitCursor(state=True)
    cmds.undoInfo(openChunk=True, chunkName="MACT_CurrentTimeIntervalBake")
    try:
        try:
            cmds.refresh(suspend=True)
        except Exception:
            pass

        for curve in curves:
            times = bake_get_curve_times(curve)
            interval = bake_find_interval_around_current(times, current_time)
            if not interval:
                skipped += 1
                continue

            plug = bake_get_driven_plug(curve)
            if not plug:
                skipped += 1
                continue

            interval_to_plugs.setdefault(interval, []).append(plug)

        baked_curve_count = 0
        baked_group_count = 0

        for interval, plugs in sorted(interval_to_plugs.items(), key=lambda x: x[0][0]):
            unique_plugs = []
            seen = set()
            for plug in plugs:
                if plug not in seen:
                    seen.add(plug)
                    unique_plugs.append(plug)

            if not unique_plugs:
                continue

            start, end = interval
            cmds.bakeResults(
                unique_plugs,
                time=(start, end),
                sampleBy=sample_by,
                disableImplicitControl=True,
                preserveOutsideKeys=True,
                sparseAnimCurveBake=False,
                removeBakedAttributeFromLayer=False,
                removeBakedAnimFromLayer=False,
                minimizeRotation=False,
                simulation=False,
            )
            baked_group_count += 1
            baked_curve_count += len(unique_plugs)
    finally:
        try:
            cmds.refresh(suspend=False)
            cmds.refresh(force=True)
        except Exception:
            pass
        cmds.undoInfo(closeChunk=True)
        cmds.waitCursor(state=False)

    msg = u"現在位置ベイク 完了 / 現在={} / ベイク={} / 区間グループ={} / スキップ={}"
    msg = msg.format(current_time, baked_curve_count, baked_group_count, skipped)
    _set_status(msg)
    _show_inview(u"完了: 現在位置ベイク / ベイク <hl>{}</hl> / スキップ <hl>{}</hl>".format(baked_curve_count, skipped))


# =========================================================
# 5) グラフ 0地点処理
# =========================================================

def graph_zero_as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def graph_zero_get_selected_curve_key_data():
    curves = graph_zero_as_list(cmds.keyframe(query=True, selected=True, name=True))
    if not curves:
        return []

    result = []
    for curve in sorted(set(curves)):
        times = graph_zero_as_list(cmds.keyframe(curve, query=True, selected=True, timeChange=True))
        values = graph_zero_as_list(cmds.keyframe(curve, query=True, selected=True, valueChange=True))
        if not times or not values:
            continue

        pair_count = min(len(times), len(values))
        pairs = list(zip(times[:pair_count], values[:pair_count]))
        pairs.sort(key=lambda item: item[0])
        if pairs:
            result.append((curve, pairs))
    return result


def graph_zero_set_key_value(curve, key_time, new_value):
    cmds.keyframe(curve, edit=True, time=(key_time, key_time), valueChange=new_value)


def graph_zero_apply_pattern(curve_key_data, zero_index):
    modified_key_count = 0
    processed_curve_count = 0
    skipped_curve_count = 0

    for curve, pairs in curve_key_data:
        if len(pairs) < 2:
            skipped_curve_count += 1
            continue

        if zero_index < 0 or zero_index >= len(pairs):
            skipped_curve_count += 1
            continue

        times = [pair[0] for pair in pairs]
        values = [pair[1] for pair in pairs]
        key_count = len(values)

        right_index = zero_index
        right_step = 0
        while right_index < (key_count - 1):
            current_value = values[right_index]
            next_index = right_index + 1
            next_value = values[next_index]

            if right_step % 3 == 0:
                mirrored_value = (current_value * 2.0) - next_value
                values[next_index] = mirrored_value
                graph_zero_set_key_value(curve, times[next_index], mirrored_value)
                modified_key_count += 1
            else:
                delta = current_value - next_value
                for group_index in range(next_index, key_count):
                    values[group_index] += delta
                    graph_zero_set_key_value(curve, times[group_index], values[group_index])
                    modified_key_count += 1

            right_index += 1
            right_step += 1

        left_index = zero_index - 1
        while left_index >= 0:
            current_value = values[left_index]
            right_value = values[left_index + 1]
            delta = right_value - current_value

            for group_index in range(0, left_index + 1):
                values[group_index] += delta
                graph_zero_set_key_value(curve, times[group_index], values[group_index])
                modified_key_count += 1

            left_index -= 1

        processed_curve_count += 1

    return modified_key_count, processed_curve_count, skipped_curve_count


def execute_graph_zero_point_tool(*_):
    curve_key_data = graph_zero_get_selected_curve_key_data()
    if not curve_key_data:
        cmds.warning("選択キーが見つかりません。Graph Editor でキーを選択してください。")
        _set_status("0地点処理: Graph Editor でキー選択が必要です。")
        return

    zero_index = 0
    try:
        zero_index = cmds.intField(GRAPH_ZERO_INDEX_FIELD, q=True, v=True)
    except Exception:
        zero_index = 0

    if zero_index < 0:
        cmds.warning("0地点は 0 以上で指定してください。")
        _set_status("0地点処理: 0地点は0以上で指定してください。")
        return

    cmds.undoInfo(openChunk=True, chunkName="MACT_GraphZeroPoint")
    try:
        cmds.refresh(suspend=True)
        modified_key_count, processed_curve_count, skipped_curve_count = graph_zero_apply_pattern(
            curve_key_data,
            zero_index,
        )
    finally:
        try:
            cmds.refresh(suspend=False)
            cmds.refresh(force=True)
        except Exception:
            pass
        cmds.undoInfo(closeChunk=True)

    msg = u"0地点処理 完了 / 0地点={} / 処理カーブ={} / 変更回数={} / スキップ={}"
    msg = msg.format(zero_index, processed_curve_count, modified_key_count, skipped_curve_count)
    _set_status(msg)
    _show_inview(u"完了: 0地点処理 / カーブ <hl>{}</hl> / 変更 <hl>{}</hl>".format(processed_curve_count, modified_key_count))


# =========================================================
# UI
# =========================================================

def _build_match_tab(parent):
    body = cmds.columnLayout(parent=parent, adjustableColumn=True, rowSpacing=6)
    cmds.text(label=u"最初に選択したオブジェクトを基準", align="left")
    cmds.text(label=u"Anim Layer Editorで選択中のレイヤーだけ対象", align="left")
    cmds.text(label=u"基準に無いキー時刻を、他の選択オブジェクトから削除", align="left")
    cmds.separator(h=6, style="in")
    cmds.button(label=u"基準キー以外を削除", h=34, c=execute_match_keys_cut_only_layer)
    return body


def _build_gap_tab(parent):
    body = cmds.columnLayout(parent=parent, adjustableColumn=True, rowSpacing=6)
    cmds.text(label=u"最後に選択したオブジェクトを基準", align="left")
    cmds.text(label=u"再生範囲内のキー区間の隙間を検出して前詰め", align="left")
    cmds.text(label=u"他の選択オブジェクトも同じ量だけ前詰め", align="left")
    cmds.separator(h=6, style="in")
    cmds.button(label=u"キーギャップを詰める", h=34, c=execute_gap_closer)
    return body


def _build_edge_tab(parent):
    body = cmds.columnLayout(parent=parent, adjustableColumn=True, rowSpacing=6)
    cmds.text(label=u"選択オブジェクト + 選択レイヤー + 再生範囲を使用", align="left")

    row = cmds.rowLayout(parent=body, numberOfColumns=2, adjustableColumn=2, columnWidth2=(110, 210))
    cmds.text(label=u"前後削除フレーム")
    cmds.intField(TRIM_FIELD, v=10, minValue=0)
    cmds.setParent(body)

    cmds.checkBox(TRIM_FLAT_CHECK, label=u"フラット化", v=False)

    cmds.separator(h=6, style="in")
    cmds.button(label=u"端キー整理", h=32, c=execute_trim_delete)
    cmds.button(label=u"最小接線を最大接線へ", h=28, c=copy_min_to_max)
    cmds.button(label=u"最大接線を最小接線へ", h=28, c=copy_max_to_min)
    return body


def _build_bake_tab(parent):
    body = cmds.columnLayout(parent=parent, adjustableColumn=True, rowSpacing=6)
    cmds.text(label=u"現在フレームの直前キー〜直後キーだけをベイク", align="left")
    cmds.text(label=u"対象: シーン内の全アニメーションカーブ / 範囲外は維持", align="left")

    row = cmds.rowLayout(parent=body, numberOfColumns=2, adjustableColumn=2, columnWidth2=(90, 220))
    cmds.text(label=u"Sample By")
    cmds.floatField(BAKE_SAMPLE_FIELD, value=1.0, precision=3)
    cmds.setParent(body)

    cmds.separator(h=6, style="in")
    cmds.button(label=u"現在位置ベイク", h=34, c=execute_current_time_interval_bake)
    return body


def _build_graph_zero_tab(parent):
    body = cmds.columnLayout(parent=parent, adjustableColumn=True, rowSpacing=6)
    cmds.text(label=u"Graph Editorで選択したキーを時間順で処理", align="left")
    cmds.text(label=u"右側: 反転 → 合わせ → 合わせ を繰り返し", align="left")
    cmds.text(label=u"左側: 0地点から逆順で数値合わせ", align="left")

    row = cmds.rowLayout(parent=body, numberOfColumns=2, adjustableColumn=2, columnWidth2=(90, 220))
    cmds.text(label=u"0地点")
    cmds.intField(GRAPH_ZERO_INDEX_FIELD, v=0, minValue=0)
    cmds.setParent(body)

    cmds.text(label=u"先頭キーを0として指定", align="left")
    cmds.separator(h=6, style="in")
    cmds.button(label=u"0地点処理を実行", h=34, c=execute_graph_zero_point_tool)
    return body


def show_maya_anim_compact_tools():
    if cmds.window(WINDOW_NAME, exists=True):
        cmds.deleteUI(WINDOW_NAME)

    win = cmds.window(WINDOW_NAME, title=WINDOW_TITLE, sizeable=False, widthHeight=(390, 300))
    root = cmds.columnLayout(parent=win, adjustableColumn=True, rowSpacing=6)

    cmds.separator(h=6, style="none")
    cmds.text(label=u"用途ごとに5つへ整理した統合UI", align="left")

    tabs = cmds.tabLayout(TAB_LAYOUT, parent=root, innerMarginWidth=6, innerMarginHeight=6)

    tab1 = cmds.columnLayout(parent=tabs, adjustableColumn=True)
    _build_match_tab(tab1)

    tab2 = cmds.columnLayout(parent=tabs, adjustableColumn=True)
    _build_gap_tab(tab2)

    tab3 = cmds.columnLayout(parent=tabs, adjustableColumn=True)
    _build_edge_tab(tab3)

    tab4 = cmds.columnLayout(parent=tabs, adjustableColumn=True)
    _build_bake_tab(tab4)

    tab5 = cmds.columnLayout(parent=tabs, adjustableColumn=True)
    _build_graph_zero_tab(tab5)

    cmds.tabLayout(
        tabs,
        e=True,
        tabLabel=((tab1, u"基準キー削除"), (tab2, u"ギャップ詰め"), (tab3, u"端キー/接線"), (tab4, u"現在位置ベイク"), (tab5, u"0地点処理"))
    )

    cmds.setParent(root)
    cmds.separator(h=4, style="none")
    cmds.text(STATUS_TEXT, label=u"待機中", align="left")
    cmds.separator(h=6, style="none")
    cmds.showWindow(win)


show_maya_anim_compact_tools()
