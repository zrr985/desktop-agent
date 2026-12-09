"""把 Markdown 章节和 TXT 正文读成可引用的片段。"""

def split_markdown(text, source):
    title = ""
    current = {"heading": "正文", "lines": []}
    sections = [current]

    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            current = {"heading": line[3:].strip(), "lines": []}
            sections.append(current)
        else:
            current["lines"].append(line)

    chunks = []
    for section in sections:
        content = "\n".join(section["lines"]).strip()
        if not content:
            continue

        chunks.append({
            "chunk_id": f"{source}#{len(chunks) + 1}",
            "source": source,
            "title": title,
            "section": section["heading"],
            "text": content,
        })

    return chunks


def load_text_chunks(paths):
    all_chunks = []
    for path in paths:
        text = path.read_text(encoding="utf-8")

        if path.suffix == ".md":
            all_chunks.extend(split_markdown(text, path.name))
        else:
            all_chunks.append({
                "chunk_id": f"{path.name}#1",
                "source": path.name,
                "title": path.stem,
                "section": "正文",
                "text": text.strip(),
            })
    return all_chunks
