# 设备类型关键词集合（匹配时权重低）
_DEVICE_TYPE_TERMS = {
    "注塑机", "数控机床", "CNC", "液压系统", "传送带", "空压机", "变压器",
    "电机", "锅炉", "制冷系统", "机器人", "输送设备", "PLC", "PLC系统",
    "机床", "设备", "机器", "机器设备",
}

# 设备类型关键词的部分匹配集（n-gram 片段）
_DEVICE_TYPE_NGRAMS = set()
for _term in _DEVICE_TYPE_TERMS:
    for _i in range(len(_term)):  #len(_term) 是词的长度
        print(_i)
        for _n in [2, 3]:      #_n取值2和3
            print(_n)
            if _i + _n <= len(_term):
                _DEVICE_TYPE_NGRAMS.add(_term[_i:_i + _n])

print(_DEVICE_TYPE_NGRAMS)