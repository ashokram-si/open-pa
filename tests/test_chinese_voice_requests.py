"""freefall 3111 (tests from Freefall PR 1616): the offline check ignored a request in
Traditional Chinese, and took "the display is too bright" for one."""

import pytest

from openpa.decide import Question
from test_local_decider import decide


@pytest.mark.parametrize(
    "simplified, traditional",
    [
        ("打开日历", "打開行事曆"),
        ("可以打开日历吗？", "可以打開行事曆嗎？"),
        ("可以帮我关闭窗口吗", "可以幫我關閉視窗嗎"),
        ("能帮我打开日历吗？", "能幫我打開行事曆嗎？"),
        ("打开日历后点击今天", "打開行事曆後點擊今天"),
        ("输入打开日历后电脑就死机", "輸入打開行事曆後電腦就當機"),
        ("在地图里搜索车站", "在地圖裡搜尋車站"),
        ("帮我点击右边的图标", "幫我點擊右邊的圖示"),
        ("把目录栏显示出来", "把目錄欄顯示出來"),
        ("请关闭窗口", "請關閉視窗"),
        ("输入文字", "輸入文字"),
        # Keep the verb when the first character of its object looks like part of a noun.
        ("输入法语单词", "輸入法語單字"),
        ("输入法律条文", "輸入法律條文"),
        ("显示器材清单", "顯示器材清單"),
        ("点击量表", "點擊量表"),
        ("请点击了解更多", "請點擊了解更多"),
        ("搜索输入法", "搜尋輸入法"),
        ("输入法有问题，打开设置", "輸入法有問題，打開設定"),
        ("我刚打开了浏览器，搜索新闻", "我剛打開了瀏覽器，搜尋新聞"),
    ],
)
def test_chinese_voice_requests_in_both_scripts(simplified, traditional):
    q = Question("addressed_to_agent", "predicate", "Is this for the agent?")
    for text in (simplified, traditional):
        assert decide(q, text=text)[0].probability > 0.5, text


@pytest.mark.parametrize(
    "text",
    [
        "输入法有问题",
        "我的輸入法壞了",
        "显示器太亮了",
        "顯示器還有貨嗎",
        "可以看到他打开日历",
        "可以看到他打開行事曆",
        "能看到他打开日历",
        "能看到他打開行事曆",
        "打开日历后电脑就死机",
        "打開行事曆後電腦就當機",
        "打开设置后就闪退了",
        "打開設定後就閃退了",
        "可以用这个输入法吗？",
        "可以用這個輸入法嗎？",
        "这段视频的点击量已经过万了",
        "點擊率上升了",
        "搜索引擎很慢",
        "我刚打开冰箱就忘了要拿什么",
        "剛剛關閉了分頁",
        "查找起来挺方便的",
        "手錶顯示我今天已經走了一萬步了",
        "附近那間游泳池每到冬天就會關閉兩個月",
    ],
)
def test_chinese_nouns_and_reports_are_not_requests(text):
    q = Question("addressed_to_agent", "predicate", "Is this for the agent?")
    assert decide(q, text=text)[0].probability < 0.5
