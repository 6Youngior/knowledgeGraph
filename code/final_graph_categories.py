"""Controlled vocabulary for comparing disclosed issuer businesses."""

GROUPS = {
    "chips": "芯片与制造",
    "optics": "光互联",
    "computing": "服务器与基础设施",
    "facilities": "数据中心与能源",
    "software": "软件与 AI 应用",
}

# Business labels express the granularity of the evidence, not the current
# company research-pool tags. Exact table aliases are separately enumerated.
BUSINESSES = {
    "cpu": ("通用处理器", "chips", r"CPU(?:芯片|处理器)?|通用处理器|通用微处理器|中央处理器", r"CPU(?:及[^，。]{1,8})?|通用处理器(?:芯片)?"),
    "ai-chip": ("AI 加速芯片", "chips", r"人工智能芯片|智能芯片|AI芯片|AI加速芯片|智能处理器芯片|GPU(?:芯片)?|DCU(?:芯片)?|协处理器|加速卡|云端智能芯片", r"人工智能芯片|智能芯片|加速卡|GPU芯片|协处理器"),
    "soc": ("嵌入式 SoC 芯片", "chips", r"SoC芯片|系统级芯片|智能应用处理器芯片|智能音频(?:SoC)?芯片|智能音视频SoC芯片", r"SoC芯片|系统级芯片|智能应用处理器芯片|智能音频芯片"),
    "memory": ("存储芯片", "chips", r"存储器芯片|存储芯片|存储器(?:产品)?|闪存芯片|NORFlash|NANDFlash|非挥发性?存储器", r"存储器(?:芯片|产品)?|存储芯片|闪存芯片|非挥发存储器|NORFlash|NANDFlash"),
    "mcu": ("微控制器", "chips", r"微控制器(?:芯片)?|MCU(?:芯片|产品)?|微控制器产品", r"微控制器(?:芯片|产品)?|MCU(?:芯片|产品)?"),
    "memory-interface": ("内存接口芯片", "chips", r"内存接口芯片|内存接口及模组配套芯片|内存模组配套芯片", r"内存接口芯片|内存接口及模组配套芯片|内存模组配套芯片"),
    "fpga": ("可编程逻辑芯片", "chips", r"FPGA(?:芯片)?|可编程逻辑(?:器件|芯片)|现场可编程门阵列", r"FPGA(?:芯片|及其他产品)?|可编程逻辑(?:器件|芯片)"),
    "security-chip": ("安全芯片", "chips", r"智能安全芯片|安全与识别芯片|智能卡芯片|安全芯片", r"智能安全芯片|安全与识别芯片|智能卡芯片|安全芯片|智能卡安全芯片"),
    "foundry": ("晶圆代工", "chips", r"晶圆(?:代工|制造代工|制造服务)|半导体晶圆代工|集成电路晶圆代工|特色工艺晶圆代工", r"晶圆代工(?:业务|服务)?|晶圆制造(?:及配套)?服务|集成电路晶圆制造(?:及配套服务)?"),
    "packaging": ("芯片封装与测试", "chips", r"(?:集成电路|芯片|半导体)(?:成品制造[、及和与]测试|封装[和与及、]?测试|封装测试|封测|封装)|集成电路的封装和测试", r"集成电路(?:封装测试|封装|封测)|芯片(?:封装测试|封装|封测)|封装测试(?:服务)?|半导体(?:先进)?封装(?:测试)?"),
    "advanced-packaging": ("先进封装", "chips", r"先进封装(?:技术服务|业务|服务|产品)?", r"先进封装(?:业务|服务|产品)?"),
    "transceiver": ("光模块", "optics", r"光(?:通信|传输)?收发模块|光通信模块|光模块|光电收发模块", r"(?:高速率?|高速率?数通|高端|光通信|光收发|数通|通信)?光(?:通信)?(?:收发)?模块(?:产品)?|光收发模块(?:产品)?"),
    "optical-components": ("光器件", "optics", r"(?:光电子|光通信|光学|光无源|光有源)器件|光器件|光通信元器件", r"光(?:电子|通信|学|无源|有源)?器件(?:产品)?|光通信元器件(?:产品)?|光无源器件"),
    "optical-chip": ("光芯片", "optics", r"光芯片|光通信芯片|激光器芯片|DFB激光器芯片", r"光芯片(?:产品)?|光通信芯片|激光器芯片"),
    "optical-connector": ("光纤连接器与组件", "optics", r"光纤(?:连接器|连接组件|连接器件)|陶瓷插芯|MT插芯|光纤连接产品", r"光纤(?:连接器|连接组件|连接器件)|陶瓷插芯|MT插芯|光纤连接产品"),
    "server": ("服务器", "computing", r"(?<!云)(?:机架|机柜|通用|高端|整机|智能|边缘|计算|AI)?服务器(?:整机|及部件)?", r"服务器(?:及部件|业务|产品)?|(?:通用|整机|计算|AI)服务器|计算机服务器"),
    "ai-server": ("AI 服务器", "computing", r"AI服务器|人工智能服务器|智算服务器|算力服务器", r"AI服务器(?:产品)?|人工智能服务器|智算服务器|算力服务器"),
    "storage-system": ("存储设备与系统", "computing", r"存储(?:产品|设备|系统|解决方案)|企业级[^，、和]{0,8}存储", r"存储(?:产品|设备|系统)|(?:智能|分布式)存储(?:产品|设备|系统)?"),
    "network-hardware": ("网络设备", "computing", r"网络设备|交换机(?:产品)?|路由器(?:产品)?", r"网络设备(?:产品)?|通信网络设备|交换机(?:产品)?|路由器(?:产品)?"),
    "ict-distribution": ("IT 产品分销", "computing", r"IT产品分销|ICT产品分销|信息技术产品分销|IT分销", r"(?:IT|ICT)产品分销(?:与供应链服务)?|IT分销|IT分销业务"),
    "data-center": ("数据中心运营服务", "facilities", r"数据中心(?:运营|运维|托管|租赁)服务|数据中心运营(?:业务)?|IDC(?:服务|业务|运营|机柜托管)|互联网数据中心(?:服务|业务)", r"数据中心(?:运营|运维|托管|租赁)?(?:业务|服务)|IDC(?:业务|服务)|互联网数据中心(?:服务|业务)"),
    "data-center-cooling": ("机房温控", "facilities", r"机房(?:空调|温控|环境控制)|数据中心(?:温控|冷却|制冷)(?:设备|系统|产品|解决方案)?|精密空调", r"机房(?:空调|温控|环境控制)(?:产品|设备|解决方案)?|数据中心(?:温控|制冷|冷却)(?:产品|设备)?|精密空调(?:设备)?"),
    "liquid-cooling": ("液冷设备与系统", "facilities", r"液冷(?:设备|系统|解决方案|产品|温控系统)|冷板式液冷|浸没式液冷", r"液冷(?:设备|系统|产品|解决方案|温控系统)|冷板式液冷|浸没式液冷"),
    "ups": ("不间断电源", "facilities", r"不间断电源|UPS(?:电源|产品|系统)?", r"不间断电源(?:产品)?|UPS(?:电源|产品|系统)?"),
    "power-thermal": ("电力电子冷却", "facilities", r"水冷设备|水冷系统|水冷产品|电力电子(?:热管理|冷却)", r"水冷设备|水冷系统|水冷产品|电力电子(?:热管理|冷却)(?:设备|系统)?|直流水冷产品|新能源发电水冷产品"),
    "cloud": ("云计算服务", "software", r"云计算服务|云服务(?:业务)?|云计算平台|云管理平台|云运营服务", r"云计算(?:服务|业务|平台)|云服务(?:业务)?|云计算与?云服务|企业级云服务"),
    "llm": ("大模型及服务", "software", r"通用大模型|大语言模型|讯飞星火(?:认知)?大模型|天工大模型|大模型(?:服务|产品)", r"大模型(?:业务|服务|产品)|大语言模型|通用大模型"),
    "office": ("办公软件", "software", r"WPSOffice|办公软件(?:产品)?|办公服务(?:业务)?", r"WPS(?:Office|办公软件)|办公软件(?:产品)?|办公软件及(?:相关)?服务"),
    "speech-ai": ("智能语音技术", "software", r"智能语音(?:技术|产品|服务)|语音合成|语音识别", r"智能语音(?:技术|产品|服务)|语音合成|语音识别"),
    "software-service": ("软件开发与技术服务", "software", r"软件开发(?:服务)?|软件技术服务|软件外包(?:服务)?|软件与信息技术服务", r"软件开发(?:及技术)?服务|软件技术服务|软件外包(?:服务)?|软件与信息技术服务|软件技术服务和数字化运营服务"),
    "online-game": ("网络游戏", "software", r"网络游戏(?:业务|服务)?|游戏运营(?:服务)?|游戏发行业务", r"网络游戏(?:业务|服务)?|游戏(?:运营|发行)(?:业务|服务)?|游戏业务"),
}

# Review guards for the ambiguous narrative route. They limit vocabulary
# collisions (e.g. an IC designer listing products which *use* its chips).
# A name/category pair still requires a quote from that particular dated report.
ISSUER_VOCABULARY = {
    "688041.SH": "cpu ai-chip", "000977.SZ": "server ai-server storage-system", "603019.SH": "server ai-server storage-system cloud",
    "688256.SH": "ai-chip", "601138.SH": "server ai-server network-hardware", "688981.SH": "foundry",
    "000938.SZ": "server ai-server storage-system network-hardware ict-distribution cloud software-service",
    "300308.SZ": "transceiver optical-components", "603986.SH": "memory mcu", "688008.SH": "cpu memory-interface",
    "688047.SH": "cpu", "002049.SZ": "memory security-chip fpga", "688385.SH": "security-chip fpga memory",
    "688608.SH": "soc", "603893.SH": "soc", "688347.SH": "foundry", "600584.SH": "packaging advanced-packaging",
    "002156.SZ": "packaging advanced-packaging", "002185.SZ": "packaging advanced-packaging", "688249.SH": "foundry",
    "688362.SH": "packaging advanced-packaging", "000034.SZ": "server ict-distribution cloud", "002261.SZ": "server ai-server software-service cloud",
    "603296.SH": "server ai-server storage-system", "301236.SZ": "software-service cloud server", "300502.SZ": "transceiver",
    "300394.SZ": "optical-components optical-connector", "002281.SZ": "transceiver optical-components optical-chip",
    "688498.SH": "optical-chip", "300570.SZ": "transceiver optical-components optical-connector",
    "002837.SZ": "data-center-cooling liquid-cooling", "301018.SZ": "data-center-cooling liquid-cooling",
    "002335.SZ": "data-center ups liquid-cooling", "603912.SH": "data-center-cooling liquid-cooling data-center",
    "300499.SZ": "power-thermal liquid-cooling", "002230.SZ": "speech-ai llm", "300418.SZ": "online-game llm",
    "688111.SH": "office",
}

# Exact issuer terminology attested in the development corpus. These patterns
# match an assertion, not a company-name/category shortcut. The matched raw
# passage is retained and dates are read from each matching report.
ISSUER_ASSERTIONS = {
    "688047.SH": {
        "cpu": r"公司主营业务为处理器及配套芯片的研制、销售及服务|龙芯中科研制的芯片包括龙芯1号",
    },
    "000938.SZ": {
        "server": r"(?:[1-9]、)服务器:[^。；]{0,55}服务器",
        "cloud": r"(?:[1-9]、)云计算与云服务:[^。；]{6,90}",
        "storage-system": r"(?:[1-9]、)存储产品:[^。；]{6,70}",
    },
    "002261.SZ": {
        "server": r"(?:公司自主品牌|公司推出|公司发布)[^。；]{0,48}兆瀚[^。；]{0,64}(?:通用|高性能|推理)服务器",
        "ai-server": r"公司推出兆瀚[^。；]{0,65}推理服务器|面向全国发布[“\"]兆瀚[”\"]智能计算产品品牌及AI推理服务器",
    },
    "301236.SZ": {
        "software-service": r"软通动力数字技术服务业务实现营业收入|软件(?:与数字技术服务|技术服务和数字化运营服务)[^。；]{0,27}(?:核心|主营)业务",
    },
    "002837.SZ": {
        "data-center-cooling": r"公司的机房温控节能产品主要针对(?:数据中心|算力设备|计算设备)[^。；]{1,50}",
        "liquid-cooling": r"英维克推出[^。；]{0,28}液冷解决方案|英维克(?:公司)?[^。；]{0,15}(?:开发了|发布了|推出了)[^。；]{0,30}液冷(?:系统|解决方案)",
    },
    "002230.SZ": {
        "speech-ai": r"科大讯飞自创业以来持续聚焦智能语音[^。；]{1,55}|公司持续聚焦智能语音、自然语言理解[^。；]{1,40}",
        "llm": r"讯飞星火(?:认知)?大模型已从通用模型上衍生出|公司(?:正式)?发布讯飞星火(?:认知)?大模型",
    },
    "603296.SH": {
        "server": r"公司已构建AI服务器、通用服务器|公司数据产品业务发展迅速,是国内为数不多能够提供从通用服务器",
        "ai-server": r"公司已构建AI服务器、通用服务器|公司数据产品业务发展迅速,是国内为数不多能够提供从通用服务器、异构人工智能服务器",
    },
    "300502.SZ": {
        "transceiver": r"业务主要涵盖全系列光通信应用的光模块|公司[^。；]{0,15}专注于光模块的研发、生产和销售",
    },
    "002281.SZ": {
        "transceiver": r"公司光模块产品覆盖[^。；]{2,55}|传输收发模块包括[^。；]{3,55}的光模块产品|公司开发适配[^。；]{1,25}的高速光收发模块",
    },
    "300570.SZ": {
        "transceiver": r"有源产品主要包括实现光电信号转换的有源光缆和光模块|光模块、有源光缆实现光电光有源产品\(AOC\)等信号转换",
    },
    "600584.SH": {
        "packaging": r"长电科技是全球领先的集成电路制造与技术服务提供商[^。；]{1,110}封装、成品测试|公司所属行业为半导体芯片成品制造和测试子行业",
    },
}
