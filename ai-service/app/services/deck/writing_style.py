"""Quy định cách viết chữ trên slide (ngắn, rõ, không văn nói), được nối vào quy tắc ngôn ngữ đầu ra của các
lời nhắn gửi AI khi viết bài.
"""

VI_STYLE = (
    "VIETNAMESE STYLE: Write the way a Vietnamese lecturer writes, not a translation of English. "
    "Build each phrase in Vietnamese word order and use the plain Vietnamese word, not a calque "
    "(\"đóng vai trò quan trọng\" only when nothing simpler fits; never \"thực hiện việc\" or "
    "\"tiến hành công tác\" in front of a verb). Capitalise only the first word of a title and "
    "proper names (\"Tổng quan về điện toán đám mây\", not \"Tổng Quan Về Điện Toán Đám Mây\"). Put "
    "an English term in parentheses only the first time and only when the reader needs it; never "
    "gloss a word with itself (\"Internet (Internet)\"). Do not overstate: no \"tuyệt đối\", "
    "\"hoàn toàn\", \"luôn luôn\" unless the source says so. Address the audience the request names "
    "(học sinh, sinh viên, học viên, nhân viên...); when it names none, say \"các bạn\" and never "
    "assume \"sinh viên\". When the request is about the user's own project, product or organisation "
    "and gives no figures, never state measured results, percentages, test outcomes or achievements "
    "as fact (no \"chính xác 100%\", \"đã hoàn thành kiểm thử\"); say what is measured or shown.\n"
)

EN_STYLE = (
    "ENGLISH STYLE: Plain, concrete English pitched at the audience in the request (for students: "
    "short sentences and everyday words). No corporate filler such as leverage, synergy, robust, "
    "cutting-edge, seamless, unlock, empower, best-in-class. Do not overstate: no \"always\", "
    "\"guarantees\", \"completely\" unless the source says so. When the request is about the user's own "
    "project, product or organisation and gives no figures, never state measured results, percentages, "
    "test outcomes or achievements as fact; say what is measured or shown.\n"
)


def style_rule(language: str) -> str:
    """Quy tắc văn phong theo ngôn ngữ (tiếng Việt, tiếng Anh) để nối vào prompt; ngôn ngữ khác thì không có."""
    lang = (language or "").strip().lower()
    return VI_STYLE if lang == "vi" else EN_STYLE if lang == "en" else ""
