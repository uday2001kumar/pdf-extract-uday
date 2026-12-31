import re

LINE_TOLERANCE_PT = 4.0
VALUE_BREAK_GAP_PT = 18.0
COLUMN_GAP_PT = 10.0

INDIAN_PLATE_RE = re.compile(r"^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$")
DATE_DMY_RE = re.compile(r"^\d{2}([-/])\d{2}\1\d{4}$")
DATE_YMD_RE = re.compile(r"^\d{4}([-/])\d{2}\1\d{2}$")
CURRENCY_NUM_RE = re.compile(r"^\d{1,3}(?:,\d{3})*\.\d{2}$|^\d+\.\d{2}$")
PREFIX_HYPHEN_NUM_RE = re.compile(r"^([A-Z]{2,6})([-/_])(\d{2,8})$")
ALNUM_CODE_RE = re.compile(r"^[A-Z0-9]+$")


def _clean(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _compact(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def group_lines(words):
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


def find_phrase_bbox(pages_words, phrase, prefer_page=None):
    """Find (page_idx, line_idx, start_word_idx, end_word_idx, bbox) for phrase."""
    target = _compact(phrase)
    if not target or not pages_words:
        return []

    matches = []
    for page_idx, words in enumerate(pages_words):
        lines = group_lines(words)
        for line_idx, line in enumerate(lines):
            line_words = line["words"]
            for start in range(len(line_words)):
                acc = ""
                for end in range(start, len(line_words)):
                    piece = _compact(line_words[end]["text"])
                    if not piece:
                        if acc:
                            break
                        continue
                    acc += piece
                    if acc == target:
                        seg = line_words[start : end + 1]
                        bbox = (
                            min(w["x0"] for w in seg),
                            min(w["top"] for w in seg),
                            max(w["x1"] for w in seg),
                            max(w["bottom"] for w in seg),
                        )
                        matches.append(
                            {
                                "page_idx": page_idx,
                                "line_idx": line_idx,
                                "start": start,
                                "end": end,
                                "bbox": bbox,
                                "lines": lines,
                            }
                        )
                        break
                    if not target.startswith(acc):
                        break

    if prefer_page is not None:
        matches.sort(key=lambda m: (0 if m["page_idx"] == prefer_page else 1, m["page_idx"], m["line_idx"]))
    return matches


def infer_pattern(example):
    """Infer a reusable regex pattern and specificity metadata from a sample value."""
    raw = _clean(example)
    if not raw:
        return None

    upper = raw.upper()

    if DATE_DMY_RE.match(raw):
        return {
            "regex": r"\b\d{2}[-/]\d{2}[-/]\d{4}\b",
            "label": "date (DD-MM-YYYY)",
            "unique": False,
        }

    if DATE_YMD_RE.match(raw):
        return {
            "regex": r"\b\d{4}[-/]\d{2}[-/]\d{2}\b",
            "label": "date (YYYY-MM-DD)",
            "unique": False,
        }

    if INDIAN_PLATE_RE.match(upper):
        return {
            "regex": r"\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}\b",
            "label": "vehicle regn. no",
            "unique": True,
        }

    prefix_match = PREFIX_HYPHEN_NUM_RE.match(upper)
    if prefix_match:
        sep = re.escape(prefix_match.group(2))
        return {
            "regex": rf"\b[A-Z]{{2,6}}{sep}\d{{2,8}}\b",
            "label": f"code ({prefix_match.group(1)}{prefix_match.group(2)}###)",
            "unique": False,
        }

    if ALNUM_CODE_RE.match(upper) and any(ch.isdigit() for ch in upper) and any(ch.isalpha() for ch in upper):
        length = len(upper)
        if length >= 6:
            return {
                "regex": rf"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{{{length}}}\b",
                "label": f"{length}-char alphanumeric code",
                "unique": length >= 11,
            }

    if CURRENCY_NUM_RE.match(raw):
        return {
            "regex": r"\b\d{1,3}(?:,\d{3})*\.\d{2}\b|\b\d+\.\d{2}\b",
            "label": "amount",
            "unique": False,
        }

    if raw.isdigit() and len(raw) >= 4:
        return {
            "regex": rf"\b\d{{{len(raw)}}}\b",
            "label": f"{len(raw)}-digit number",
            "unique": False,
        }

    return None


def match_pattern(text, pattern_info):
    """Return the first substring matching pattern_info, or empty string."""
    if not pattern_info or not text:
        return ""
    match = re.search(pattern_info["regex"], text, flags=re.IGNORECASE)
    return _clean(match.group(0)) if match else ""


def _pick_best_label_match(label_matches, value_bbox):
    """Choose the label occurrence closest above or to the left of value_bbox."""
    vx0, vtop, vx1, vbottom = value_bbox
    candidates = []
    for m in label_matches:
        lx0, ltop, lx1, lbottom = m["bbox"]
        # Same line to the left of value
        if abs(ltop - vtop) <= 6.0 and lx1 <= vx0 + 6.0:
            dist = vx0 - lx1
            candidates.append((dist, "right", m))
        # Above the value and horizontally near it
        elif ltop < vtop and (vtop - lbottom) <= 45.0:
            horiz_dist = abs(lx0 - vx0)
            if horiz_dist <= 80.0:
                score = (vtop - lbottom) + horiz_dist * 0.8
                candidates.append((score, "below", m))
    if not candidates:
        return None, None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1], candidates[0][2]


def learn_template(sample_pages_words, fields_spec):
    """Learn per-field patterns and (when sample PDF provided) layout coordinates.

    fields_spec: list of {"name": str, "example": str}
    Returns (rules_by_name, summary_list).
    """
    rules = {}
    summary = []
    has_sample_coords = bool(sample_pages_words and any(sample_pages_words))

    # First pass: locate each sample value & label bbox.
    for spec in fields_spec:
        name = spec["name"]
        example = spec.get("example", "")
        pattern = infer_pattern(example)

        rule = {
            "name": name,
            "example": example,
            "pattern": pattern,
            "page_idx": None,
            "value_bbox": None,
            "label_bbox": None,
            "relation": None,
            "dx": None,
            "dy": None,
            "right_clip_x": None,
            "left_clip_x": None,
            "matched_in_sample": False,
        }

        if has_sample_coords and example:
            val_matches = find_phrase_bbox(sample_pages_words, example)
            label_matches = find_phrase_bbox(sample_pages_words, name)

            chosen_val = None
            chosen_relation = None
            chosen_label = None

            if val_matches and label_matches:
                # Prefer a value match that has a nearby matching label on the same page.
                for vm in val_matches:
                    same_page_labels = [lm for lm in label_matches if lm["page_idx"] == vm["page_idx"]]
                    relation, lm = _pick_best_label_match(same_page_labels, vm["bbox"])
                    if lm is not None:
                        chosen_val = vm
                        chosen_relation = relation
                        chosen_label = lm
                        break

            if chosen_val is None and val_matches:
                chosen_val = val_matches[0]

            if chosen_val is not None:
                rule["matched_in_sample"] = True
                rule["page_idx"] = chosen_val["page_idx"]
                rule["value_bbox"] = chosen_val["bbox"]

                # Record horizontal column bounds on the value's line to avoid bleeding into neighbors.
                val_line_words = chosen_val["lines"][chosen_val["line_idx"]]["words"]
                if chosen_val["start"] > 0:
                    prev_word = val_line_words[chosen_val["start"] - 1]
                    if chosen_val["bbox"][0] - prev_word["x1"] > COLUMN_GAP_PT:
                        rule["left_clip_x"] = prev_word["x1"] + 2.0
                if chosen_val["end"] + 1 < len(val_line_words):
                    next_word = val_line_words[chosen_val["end"] + 1]
                    if next_word["x0"] - chosen_val["bbox"][2] > COLUMN_GAP_PT:
                        rule["right_clip_x"] = next_word["x0"] - 2.0

                if chosen_label is not None:
                    rule["label_bbox"] = chosen_label["bbox"]
                    rule["relation"] = chosen_relation
                    rule["dx"] = chosen_val["bbox"][0] - chosen_label["bbox"][0]
                    rule["dy"] = chosen_val["bbox"][1] - chosen_label["bbox"][1]

                    # Also check the label's line for a right-hand neighbor column (e.g. Fuel | Address).
                    lbl_line_words = chosen_label["lines"][chosen_label["line_idx"]]["words"]
                    if chosen_relation == "below" and chosen_label["end"] + 1 < len(lbl_line_words):
                        next_lbl = lbl_line_words[chosen_label["end"] + 1]
                        if next_lbl["x0"] - chosen_label["bbox"][2] > COLUMN_GAP_PT:
                            bound = next_lbl["x0"] - 2.0
                            rule["right_clip_x"] = min(rule["right_clip_x"], bound) if rule["right_clip_x"] is not None else bound

        rules[name] = rule

        entry = {"field": name}
        if example:
            entry["example"] = example
        if pattern:
            entry["pattern"] = pattern["label"]
        if has_sample_coords and example:
            entry["matched_in_sample"] = rule["matched_in_sample"]
            if rule["relation"]:
                entry["layout"] = f"{rule['relation']} label"
            elif rule["matched_in_sample"]:
                entry["layout"] = "fixed position"
        summary.append(entry)

    # Second pass: tighten right_clip_x if another learned field sits to the right on the same row.
    all_rules = list(rules.values())
    for rule in all_rules:
        if not rule["value_bbox"]:
            continue
        vx0, vtop, vx1, vbottom = rule["value_bbox"]
        for other in all_rules:
            if other is rule or other["page_idx"] != rule["page_idx"] or not other["value_bbox"]:
                continue
            ox0, otop, ox1, obottom = other["value_bbox"]
            if abs(otop - vtop) <= 10.0 and ox0 > vx1:
                bound = ox0 - 2.0
                rule["right_clip_x"] = min(rule["right_clip_x"], bound) if rule["right_clip_x"] is not None else bound

    return rules, summary


def extract_with_rule(pages_words, rule):
    """Try relative-to-label and fixed-bbox extraction from a target PDF using a learned rule."""
    if not rule or not pages_words:
        return ""

    pattern = rule.get("pattern")
    page_idx = rule.get("page_idx")
    fallback = ""

    # 1. Relative to label (handles slight vertical/horizontal shifts across PDFs).
    if rule.get("relation") and rule.get("dx") is not None and rule.get("dy") is not None:
        label_matches = find_phrase_bbox(pages_words, rule["name"], prefer_page=page_idx)
        for lm in label_matches:
            words = pages_words[lm["page_idx"]]
            lx0, ltop, _, _ = lm["bbox"]
            target_x0 = lx0 + rule["dx"]
            target_top = ltop + rule["dy"]

            left_bound = target_x0 - 14.0
            if rule.get("left_clip_x") is not None and rule.get("label_bbox") is not None:
                left_bound = max(left_bound, lx0 + (rule["left_clip_x"] - rule["label_bbox"][0]))

            right_bound = float("inf")
            if rule.get("right_clip_x") is not None and rule.get("label_bbox") is not None:
                right_bound = lx0 + (rule["right_clip_x"] - rule["label_bbox"][0])

            line_words = [
                w for w in words
                if abs(w["top"] - target_top) <= 7.0 and w["x0"] >= left_bound and w["x0"] < right_bound
            ]
            line_words.sort(key=lambda w: w["x0"])

            selected = []
            for w in line_words:
                if selected and w["x0"] - selected[-1]["x1"] > VALUE_BREAK_GAP_PT:
                    break
                selected.append(w)

            candidate = _clean(" ".join(w["text"] for w in selected))
            if not candidate:
                continue
            if pattern:
                pat_val = match_pattern(candidate, pattern)
                if pat_val:
                    return pat_val
                if not fallback:
                    fallback = candidate
            else:
                return candidate

    # 2. Fixed coordinate zone (works even if the label itself has an OCR typo or shifted).
    if rule.get("value_bbox") is not None and page_idx is not None and page_idx < len(pages_words):
        vx0, vtop, vx1, vbottom = rule["value_bbox"]
        left_bound = max(vx0 - 14.0, rule["left_clip_x"]) if rule.get("left_clip_x") is not None else vx0 - 14.0
        right_bound = rule["right_clip_x"] if rule.get("right_clip_x") is not None else float("inf")

        zone_words = [
            w for w in pages_words[page_idx]
            if (vtop - 8.0) <= w["top"] <= (vbottom + 8.0)
            and w["x0"] >= left_bound
            and w["x0"] < right_bound
        ]
        zone_words.sort(key=lambda w: (w["top"], w["x0"]))
        lines = group_lines(zone_words)
        if lines:
            # Pick the line closest vertically to the sample value's top.
            lines.sort(key=lambda ln: abs(ln["top"] - vtop))
            best_words = lines[0]["words"]
            selected = []
            for w in best_words:
                if selected and w["x0"] - selected[-1]["x1"] > VALUE_BREAK_GAP_PT:
                    break
                selected.append(w)
            candidate = _clean(" ".join(w["text"] for w in selected))
            if candidate:
                if pattern:
                    pat_val = match_pattern(candidate, pattern)
                    if pat_val:
                        return pat_val
                    if not fallback:
                        fallback = candidate
                else:
                    return candidate

    return fallback
