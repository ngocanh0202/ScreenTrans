package dev.screentrans.core.ui

import screentrans.text.TermEdit

/** Asked before something that cannot be taken back; [yes]: the button that does it. */
data class Question(val title: String, val text: String, val yes: String, val no: String = "Không xóa")

object Questions {
    /** [game]: its name, null for all. */
    fun clearHistory(game: String?) = Question("Xóa lịch sử của ${game ?: "mọi game"}?",
        "Không lấy lại được. Các bản dịch app nhớ để dùng lại, của mọi game, cũng bị xóa.\n\nThuật ngữ, câu bạn đã sửa, ngữ cảnh của bộ dịch trực tuyến và dữ liệu dịch " +
            "(translations.jsonl, corrections.jsonl) vẫn còn.", "Xóa")

    /** [users]: the games that chose it; [isDefault]: it also stands in for others; [listed]: it can be downloaded again;
     * [instead]: the model those games use then. */
    fun deleteModel(label: String, users: List<String>, isDefault: Boolean, listed: Boolean,
                    instead: String = if (isDefault) "đi kèm app" else "mặc định") = Question("Xóa $label khỏi máy này?",
        listOfNotNull(
            "Đang dùng cho: ${users.joinToString()}. Các game này sẽ dùng model $instead.".takeIf { users.isNotEmpty() },
            "Đây là model mặc định của app. Sau khi xóa, model đi kèm app sẽ thay nó.".takeIf { isDefault },
            if (listed) "Có thể tải lại khi cần." else "Model này không có trong danh sách tải: có thể không tải lại được.",
            "Model khác, lịch sử và thiết lập vẫn còn.",
        ).joinToString("\n\n"), "Xóa")

    /** [metered]: the network is paid by the megabyte (mobile data). */
    fun downloadHyMt(metered: Boolean) = Question("Tải Tencent Hy-MT3-1.8B?",
        listOfNotNull(
            "Tải 1,35 GB. Khi dịch, model dùng khoảng 1,5 GB RAM và chậm hơn model mặc định. Chỉ dùng cho Dịch một lần.",
            "Bạn đang dùng mạng di động, tải có thể tốn tiền.".takeIf { metered },
            "Hãy giữ app mở khi đang tải. Tải dở thì lần sau tải tiếp. Xóa được bất cứ lúc nào.",
        ).joinToString("\n\n"), "Tải về", "Không tải")

    fun deleteKey(provider: String) = Question("Xóa khóa $provider đã lưu?",
        "Game đang chọn $provider sẽ dịch bằng model trên máy.\n\nKhóa của nhà cung cấp khác, tên model và ghi chú vẫn còn.", "Xóa khóa")

    val deleteToken = Question("Xóa token Hugging Face đã lưu?",
        "Danh sách model riêng tư sẽ không đọc được nữa.\n\nCác model đã tải và khóa API vẫn còn.", "Xóa token")

    fun removeSubtitles(game: String) = Question("Bỏ phụ đề của $game?",
        "Bản app đang giữ sẽ bị xóa.\n\nFile bạn đã nhập và bản chia sẻ trên Hugging Face vẫn còn.", "Bỏ phụ đề")

    val restore = Question("Khôi phục từ bản sao lưu?",
        "Bị thay bằng bản trong file: thiết lập của app; thiết lập, thuật ngữ và lịch sử của các game có trong file; dữ liệu dịch " +
            "và ngữ cảnh của bộ dịch trực tuyến. Không lấy lại được bản hiện tại.\n\n" +
            "Vẫn còn: game không có trong file, khóa API, model và phụ đề đã tải.\n\nApp khôi phục ngay khi bạn chọn file.",
        "Chọn file…", "Hủy")
}

/** A row with a translation but nothing to translate: saving would drop what the user typed. */
fun hasUnfinishedTerm(rows: List<TermEdit.Row>): Boolean = rows.any { it.source.isBlank() && !it.target.isNullOrBlank() }
