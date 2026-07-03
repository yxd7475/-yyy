"""智能文本框选择：选鼠标所在"行"的文本，水平相邻合并，不上下跨行。"""
from __future__ import annotations

import logging
from typing import List, Tuple

from src.core.ocr_base import OcrBox

log = logging.getLogger(__name__)


def find_nearest_box(boxes: List[OcrBox],
                     cursor_x: int, cursor_y: int) -> int:
    """找出鼠标"所在行"的最近文本框索引（仅用于回退）。"""
    if not boxes:
        return -1

    # 1. 鼠标在 box 内部 → 直接返回
    for i, b in enumerate(boxes):
        if b.x <= cursor_x <= b.x + b.w and b.y <= cursor_y <= b.y + b.h:
            return i

    # 2. 找出与鼠标 Y 同行的 box（鼠标 Y 在 box Y 范围内或紧邻）
    heights = sorted(b.h for b in boxes)
    median_h = heights[len(heights) // 2] if heights else 20
    y_tol = max(median_h, 30)

    same_row: List[Tuple[int, OcrBox]] = []
    for i, b in enumerate(boxes):
        if (b.y - y_tol) <= cursor_y <= (b.y + b.h + y_tol):
            same_row.append((i, b))

    if same_row:
        for i, b in same_row:
            if b.x <= cursor_x <= b.x + b.w:
                return i
        best_idx = -1
        best_score = float("inf")
        for i, b in same_row:
            x_dist = _x_dist_to_box(b, cursor_x)
            width = max(b.w, 1)
            score = x_dist / (width ** 0.5)
            if score < best_score:
                best_score = score
                best_idx = i
        if best_idx >= 0:
            return best_idx

    # 3. 退回：欧氏距离最近（偏好大 box）
    best_idx = -1
    best_score = float("inf")
    for i, b in enumerate(boxes):
        cx = b.x + b.w // 2
        cy = b.y + b.h // 2
        dx = cursor_x - cx
        dy = cursor_y - cy
        dist = (dx * dx + dy * dy) ** 0.5
        area = max(b.w * b.h, 100)
        score = dist / (area ** 0.3)
        if score < best_score:
            best_score = score
            best_idx = i
    return best_idx


def _x_dist_to_box(b: OcrBox, cursor_x: int) -> int:
    """cursor X 到 box X 范围的距离（0 表示在范围内）。"""
    if cursor_x < b.x:
        return b.x - cursor_x
    elif cursor_x > b.x + b.w:
        return cursor_x - (b.x + b.w)
    return 0


def _y_overlap(a: OcrBox, b: OcrBox) -> bool:
    """两个 box 的 Y 范围是否有重叠（视为同一行）。"""
    return not (a.y + a.h < b.y or a.y > b.y + b.h)


def _merge_horizontal(boxes: List[OcrBox],
                      row_indices: List[int],
                      anchor_idx: int,
                      max_gap: int = 20) -> Tuple[List[int], Tuple[int, int, int, int]]:
    """从 anchor 向左右扩展，合并同一行水平相邻（gap < max_gap 且 Y 重叠）的 box。"""
    sorted_indices = sorted(row_indices, key=lambda i: boxes[i].x)
    try:
        anchor_pos = sorted_indices.index(anchor_idx)
    except ValueError:
        return [anchor_idx], paragraph_bbox(boxes, [anchor_idx])

    para: List[int] = [anchor_idx]

    # 向右扩展
    for i in range(anchor_pos + 1, len(sorted_indices)):
        idx = sorted_indices[i]
        prev_b = boxes[para[-1]]
        cur_b = boxes[idx]
        gap = cur_b.x - (prev_b.x + prev_b.w)
        if 0 <= gap < max_gap and _y_overlap(prev_b, cur_b):
            para.append(idx)
        else:
            break

    # 向左扩展
    for i in range(anchor_pos - 1, -1, -1):
        idx = sorted_indices[i]
        next_b = boxes[para[0]]
        cur_b = boxes[idx]
        gap = next_b.x - (cur_b.x + cur_b.w)
        if 0 <= gap < max_gap and _y_overlap(next_b, cur_b):
            para.insert(0, idx)
        else:
            break

    return para, paragraph_bbox(boxes, para)


def paragraph_bbox(boxes: List[OcrBox], indices: List[int]) -> Tuple[int, int, int, int]:
    """计算段落外接 bbox (x, y, w, h)。"""
    sel = [boxes[i] for i in indices]
    x0 = min(b.x for b in sel)
    y0 = min(b.y for b in sel)
    x1 = max(b.x + b.w for b in sel)
    y1 = max(b.y + b.h for b in sel)
    return x0, y0, x1 - x0, y1 - y0


def select_paragraph(boxes: List[OcrBox],
                    cursor_x: int, cursor_y: int,
                    max_gap: int = 20) -> Tuple[List[int], Tuple[int, int, int, int]]:
    """选鼠标所在的"行"的段落（水平合并，不上下跨行）。

    返回 (box 索引列表, 段落 bbox)。如果没有 box，返回 ([], (0,0,0,0))。
    """
    if not boxes:
        return [], (0, 0, 0, 0)

    # 1. 找 cursor Y 同行的 box 们
    heights = sorted(b.h for b in boxes)
    median_h = heights[len(heights) // 2] if heights else 20
    y_tol = max(median_h, 30)

    same_row: List[int] = []
    for i, b in enumerate(boxes):
        if (b.y - y_tol) <= cursor_y <= (b.y + b.h + y_tol):
            same_row.append(i)

    if not same_row:
        # 退回：找最近 box 单独返回
        nearest = find_nearest_box(boxes, cursor_x, cursor_y)
        if nearest < 0:
            return [], (0, 0, 0, 0)
        return [nearest], paragraph_bbox(boxes, [nearest])

    # 2. 优先：cursor X 在某个 box 的 X 范围内
    anchor = -1
    for i in same_row:
        b = boxes[i]
        if b.x <= cursor_x <= b.x + b.w:
            anchor = i
            break

    # 3. 否则：取同行中 X 最近的 box
    if anchor < 0:
        anchor = min(same_row,
                     key=lambda i: _x_dist_to_box(boxes[i], cursor_x))

    # 4. 从 anchor 向左右扩展合并水平相邻 box
    return _merge_horizontal(boxes, same_row, anchor, max_gap)
