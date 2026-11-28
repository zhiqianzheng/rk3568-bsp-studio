"""Simplified Chinese labels for the deployed COCO and MediaPipe models."""

COCO = {
    "person": "人", "bicycle": "自行车", "car": "汽车", "motorcycle": "摩托车",
    "airplane": "飞机", "bus": "公交车", "train": "火车", "truck": "卡车",
    "boat": "船", "traffic light": "红绿灯", "fire hydrant": "消防栓",
    "stop sign": "停车标志", "parking meter": "停车计费器", "bench": "长椅",
    "bird": "鸟", "cat": "猫", "dog": "狗", "horse": "马", "sheep": "羊",
    "cow": "牛", "elephant": "大象", "bear": "熊", "zebra": "斑马",
    "giraffe": "长颈鹿", "backpack": "背包", "umbrella": "雨伞",
    "handbag": "手提包", "tie": "领带", "suitcase": "行李箱", "frisbee": "飞盘",
    "skis": "滑雪板", "snowboard": "单板滑雪板", "sports ball": "球", "kite": "风筝",
    "baseball bat": "棒球棒", "baseball glove": "棒球手套", "skateboard": "滑板",
    "surfboard": "冲浪板", "tennis racket": "网球拍", "bottle": "瓶子",
    "wine glass": "高脚杯", "cup": "杯子", "fork": "叉子", "knife": "刀",
    "spoon": "勺子", "bowl": "碗", "banana": "香蕉", "apple": "苹果",
    "sandwich": "三明治", "orange": "橙子", "broccoli": "西兰花", "carrot": "胡萝卜",
    "hot dog": "热狗", "pizza": "披萨", "donut": "甜甜圈", "cake": "蛋糕",
    "chair": "椅子", "couch": "沙发", "potted plant": "盆栽", "bed": "床",
    "dining table": "餐桌", "toilet": "马桶", "tv": "电视", "laptop": "笔记本电脑",
    "mouse": "鼠标", "remote": "遥控器", "keyboard": "键盘", "cell phone": "手机",
    "microwave": "微波炉", "oven": "烤箱", "toaster": "面包机", "sink": "水槽",
    "refrigerator": "冰箱", "book": "书", "clock": "钟", "vase": "花瓶",
    "scissors": "剪刀", "teddy bear": "泰迪熊", "hair drier": "吹风机",
    "toothbrush": "牙刷",
}

GESTURES = {
    "Closed_Fist": "握拳",
    "Open_Palm": "张开手掌",
    "Pointing_Up": "食指向上",
    "Thumb_Down": "拇指向下",
    "Thumb_Up": "竖拇指",
    "Victory": "剪刀手",
    "ILoveYou": "我爱你手势",
    "None": "手势未识别",
}

# Labels in the HaGRIDv2 checkpoint, whose gesture set differs from MediaPipe.
GESTURES.update({
    "grabbing": "抓握中", "grip": "抓握", "holy": "双手合十", "point": "指向",
    "call": "打电话手势", "three3": "三指手势（三）", "timeout": "暂停手势",
    "xsign": "双手交叉", "hand_heart": "双手比心", "hand_heart2": "手指比心",
    "little_finger": "竖小指", "middle_finger": "竖中指", "take_picture": "拍照手势",
    "dislike": "拇指向下", "fist": "握拳", "four": "四指", "like": "竖拇指",
    "mute": "安静手势", "ok": "OK 手势", "one": "食指向上", "palm": "张开手掌",
    "peace": "剪刀手", "peace_inverted": "反向剪刀手", "rock": "摇滚手势",
    "stop": "停止手势", "stop_inverted": "反向停止手势", "three": "三指手势",
    "three2": "三指手势（二）", "two_up": "双指并拢", "two_up_inverted": "反向双指并拢",
    "three_gun": "三指指向", "thumb_index": "拇指与食指张开", "thumb_index2": "拇指与食指捏合",
    "no_gesture": "手势未识别",
})
