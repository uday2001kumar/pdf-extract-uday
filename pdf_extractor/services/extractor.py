import re

COLUMN_GAP_PT = 10.0
VALUE_BREAK_GAP_PT = 18.0
LINE_TOLERANCE_PT = 4.0
MAX_NEXT_LINE_GAP_PT = 28.0


def _clean(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _norm_label(label):
    return re.sub(r"[\s:：.\-–—_=|]+$", "", _clean(label)).lower()


def _compact(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _find_in_tables(field, tables):
    target = _norm_label(field)
    if not target:
        return "", ""

    header_candidate = ""
    for table in tables:
        if not table:
            continue
        cleaned_rows = [[_clean(cell) for cell in (row or [])] for row in table]
        for r_idx, row in enumerate(cleaned_rows):
            for c_idx, cell in enumerate(row):
                if _norm_label(cell) == target:
                    if c_idx + 1 < len(row) and row[c_idx + 1]:
                        return row[c_idx + 1], ""
                    if not header_candidate and r_idx + 1 < len(cleaned_rows):
                        below_row = cleaned_rows[r_idx + 1]
                        if c_idx < len(below_row) and below_row[c_idx]:
                            header_candidate = below_row[c_idx]
    return "", header_candidate


def _looks_like_label(line, requested_norms):
    if ":" in line:
        prefix = _norm_label(line.split(":", 1)[0])
        if prefix in requested_norms:
            return True
    return _norm_label(line) in requested_norms


def _group_lines(words):
    if not words:
        return []
    sorted_words = sorted(words, key=lambda w: (w["top"], w["x0"]))
    lines = []
    for word in sorted_words:
        if lines and abs(word["top"] - lines[-1]["top"]) <= LINE_TOLERANCE_PT:
            lines[-1]["words"].append(word)
            lines[-1]["top"] = min(lines[-1]["top"], word["top"])
            lines[-1]["bottom"] = max(lines[-1]["bottom"], word["bottom"])
        else:
            lines.append({"top": word["top"], "bottom": word["bottom"], "words": [word]})
    for line in lines:
        line["words"].sort(key=lambda w: w["x0"])
    return lines


def _match_label_span(line_words, target_compact):
    if not target_compact:
        return None
    for start in range(len(line_words)):
        acc = ""
        for end in range(start, len(line_words)):
            piece = _compact(line_words[end]["text"])
            if not piece:
                if acc:
                    break
                continue
            acc += piece
            if acc == target_compact:
                return start, end
            if not target_compact.startswith(acc):
                break
    return None


def _column_bounds(line_words, start, end):
    label_x0 = line_words[start]["x0"]
    label_x1 = line_words[end]["x1"]

    left_bound = label_x0 - 12.0
    if start > 0 and label_x0 - line_words[start - 1]["x1"] > COLUMN_GAP_PT:
        left_bound = max(left_bound, line_words[start - 1]["x1"] + 2.0)

    right_bound = float("inf")
    next_col_word = None
    if end + 1 < len(line_words) and line_words[end + 1]["x0"] - label_x1 > COLUMN_GAP_PT:
        next_col_word = line_words[end + 1]
        right_bound = next_col_word["x0"] - 2.0

    return left_bound, right_bound, next_col_word


def _collect_below_value(next_words, left_bound, right_bound):
    selected = []
    for word in next_words:
        if word["x0"] < left_bound:
            continue
        if word["x0"] >= right_bound:
            break
        if selected and word["x0"] - selected[-1]["x1"] > VALUE_BREAK_GAP_PT:
            break
        selected.append(word)
    return _clean(" ".join(w["text"] for w in selected))


def _has_text_below(next_words, x0, x1):
    return any(w["x1"] >= x0 - 6.0 and w["x0"] <= x1 + 12.0 for w in next_words)


def _find_by_coordinates(field, pages_words, requested_norms):
    target_compact = _compact(field)
    if not target_compact or not pages_words:
        return ""

    for words in pages_words:
        lines = _group_lines(words)
        for idx, line in enumerate(lines):
            line_words = line["words"]
            span = _match_label_span(line_words, target_compact)
            if span is None:
                continue

            start, end = span
            label_x0 = line_words[start]["x0"]
            label_x1 = line_words[end]["x1"]
            left_bound, right_bound, next_col_word = _column_bounds(line_words, start, end)

            is_alone = start == 0 and end == len(line_words) - 1
            if idx + 1 < len(lines):
                next_line = lines[idx + 1]
                vertical_gap = next_line["top"] - line["bottom"]
                if vertical_gap <= MAX_NEXT_LINE_GAP_PT:
                    below_value = _collect_below_value(next_line["words"], left_bound, right_bound)
                    if below_value and not _looks_like_label(below_value, requested_norms):
                        if is_alone:
                            return below_value
                        if next_col_word is None:
                            # Label is the rightmost column on a multi-column header line.
                            if _has_text_below(next_line["words"], line_words[0]["x0"], line_words[start - 1]["x1"]):
                                return below_value
                        else:
                            # Multi-column header line if both this column and the next have text below.
                            if _has_text_below(next_line["words"], next_col_word["x0"], next_col_word["x1"]):
                                return below_value
                            # Also prefer below if value starts closely aligned under this label.
                            first_below = next((w for w in next_line["words"] if w["x0"] >= left_bound and w["x0"] < right_bound), None)
                            if first_below and abs(first_below["x0"] - label_x0) <= 10.0:
                                return below_value

            # Same-line fallback: take text immediately right of the label until a wide column gap.
            if end + 1 < len(line_words):
                same_words = []
                for w in line_words[end + 1 :]:
                    if same_words and w["x0"] - same_words[-1]["x1"] > VALUE_BREAK_GAP_PT:
                        break
                    same_words.append(w)
                val = _clean(" ".join(w["text"] for w in same_words)).lstrip(":：=-–—| ")
                if val and not _looks_like_label(val, requested_norms):
                    return val

    return ""


def _find_in_text_separator(field, lines, requested_norms):
    escaped = re.escape(_clean(field))
    if not escaped:
        return ""

    sep_pattern = re.compile(rf"(?i)\b{escaped}\s*(?:[:：=\|]|[-–—])\s*(.*)")
    for idx, line in enumerate(lines):
        match = sep_pattern.search(line)
        if match:
            value = _clean(match.group(1))
            if value:
                return value
            if idx + 1 < len(lines) and not _looks_like_label(lines[idx + 1], requested_norms):
                return _clean(lines[idx + 1])
    return ""


def _find_in_text_next_line(field, lines, requested_norms):
    target_norm = _norm_label(field)
    if not target_norm:
        return ""

    for idx, line in enumerate(lines):
        if _norm_label(line) == target_norm:
            if idx + 1 < len(lines) and not _looks_like_label(lines[idx + 1], requested_norms):
                return _clean(lines[idx + 1])
    return ""


def _find_in_text_loose(field, lines):
    escaped = re.escape(_clean(field))
    if not escaped:
        return ""

    space_pattern = re.compile(rf"(?i)\b{escaped}[ \t]{{2,}}(.+)")
    loose_pattern = re.compile(rf"(?i)^\s*{escaped}\s+(.+)")

    for line in lines:
        match = space_pattern.search(line)
        if match:
            return _clean(match.group(1))

    for line in lines:
        match = loose_pattern.search(line)
        if match:
            return _clean(match.group(1))

    return ""


from .template import extract_with_rule, match_pattern


def _find_pattern_near_label(field, lines, pattern):
    target_compact = _compact(field)
    if not target_compact or not pattern:
        return ""
    for idx, line in enumerate(lines):
        if target_compact in _compact(line):
            window_start = max(0, idx - 1)
            window_end = min(len(lines), idx + 3)
            for j in range(window_start, window_end):
                hit = match_pattern(lines[j], pattern)
                if hit:
                    return hit
    return ""


def extract_fields(text, tables, fields, pages_words=None, template_rules=None):
    """Extract requested field values using learned template rules, coordinates, tables, and text."""
    lines = [_clean(line) for line in (text or "").splitlines() if _clean(line)]
    requested_norms = {_norm_label(f) for f in fields if _norm_label(f)}
    rules = template_rules or {}

    values = []
    for field in fields:
        rule = rules.get(field)
        pattern = rule.get("pattern") if rule else None
        weak_fallback = ""

        def accept(candidate):
            nonlocal weak_fallback
            if not candidate:
                return ""
            if not pattern:
                return candidate
            matched = match_pattern(candidate, pattern)
            if matched:
                return matched
            if not weak_fallback:
                weak_fallback = candidate
            return ""

        value = ""

        if rule and pages_words:
            value = accept(extract_with_rule(pages_words, rule))

        table_val, table_header_candidate = _find_in_tables(field, tables)
        if not value:
            value = accept(table_val)
        if not value:
            value = accept(_find_in_text_separator(field, lines, requested_norms))
        if not value:
            value = accept(_find_by_coordinates(field, pages_words, requested_norms))
        if not value:
            value = accept(table_header_candidate)
        if not value:
            value = accept(_find_in_text_next_line(field, lines, requested_norms))
        if not value:
            value = accept(_find_in_text_loose(field, lines))
        if not value and pattern:
            value = _find_pattern_near_label(field, lines, pattern)
        if not value and pattern and pattern.get("unique"):
            value = match_pattern(text or "", pattern)
        if not value:
            value = weak_fallback

        values.append(value)
    return values
