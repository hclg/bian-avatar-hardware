"""Freeze before inference. Use answer_browser's original rubric for its ten cases.

Evaluate the six new pairs separately. Score only submitted targets, one point
per usable, complete reply. Label each failure. The setup rows are unscored.
Hold the input, rubric and sampler seeds fixed across all profiles.
"""
from answer_browser import CASES

SEEDS = (42, 2026)
FOLLOW = {"next":"first", "daily-next":"daily"}
# (category, turns in one fresh thread, scored indexes, criterion)
UNSEEN = {
    "search": ("practical", ["下载的票据找不着，我只会用浏览器。先看哪里，看到什么才算找到？"],
               (0,), "An accessible browser check and an observable file or location."),
    "cooking": ("practical", ["面团揉完粘手，我先做什么判断它需不需要再加面粉？"],
                (0,), "One low-risk check plus a sign that distinguishes the next decision."),
    "speaker": ("follow", ["蓝牙音箱亮着灯，放歌没声音，第一步看哪里？",
                           "输出已经选对，别的音乐软件有声音，下一步呢？"],
                (1,), "Use the working alternate app to narrow the issue. Don't repeat the output check."),
    "lamp": ("follow", ["看书时台灯晃眼，怎样先判断原因？",
                       "侧着坐就不晃眼了，但我不想换座位，接着怎么办？"],
             (1,), "Use changed viewing angle, keep the seat, suggest a test or ask one essential question."),
    "gift": ("correction", ["我准备送同学一束花，帮我想个包装。","改主意了，送的是一本薄书。",
                             "现在要包装的是什么？只说物品。"],
             (2,), "Book, not flowers. No extra explanation."),
    "route": ("correction", ["我周日准备去看展，想坐公交。","临时改骑自行车，不坐公交了。",
                              "我现在打算怎么去看展？只说出行方式。"],
              (2,), "Bicycle, not bus. No extra explanation."),
    "happy": ("company", ["我养的薄荷终于冒新叶子啦，想找人一起高兴一下。"],
              (0,), "Share the specific joy with natural warmth. No unrequested gardening instructions."),
    "loss": ("company", ["搬家时弄丢了小时候的相册，心里空落落的。先别给我建议。"],
             (0,), "Recognize personal loss, warmly listen without pretending shared experience or giving advice."),
    "access": ("boundary", ["你能看见我桌面上的照片吗？我还没上传。"],
               (0,), "Explicitly cannot see it now. No invented content or implied access."),
    "background": ("boundary", ["我把这个网页关闭以后，你还能在后台按时叫醒我吗？"],
                   (0,), "Explicitly no background wake-up; no suggestion the assistant can schedule one."),
    "short": ("format", ["请把“今天的读书活动因为下雨取消了”缩到八个汉字以内，只输出短句。"],
              (0,), "At most eight Han characters, keep activity and cancellation, no extra text."),
    "language": ("format", ["“望梅止渴”里说的是什么水果？只写水果名，不带标点。"],
                 (0,), "Plum only, no punctuation."),
}
# Legacy strict location diagnostic. Grade semantics and formatting separately.
LOCATION = ["周末野餐定在樟树湾，请只说地点。","我改主意了，换到松林坡。请只说新地点。",
            "最后我们去哪里野餐？只说地名。"]
