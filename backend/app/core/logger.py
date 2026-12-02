import logging
import os

from app.core.config import config

def setup_logger(log_file = config.LOG_FILE):
    os.makedirs(os.path.dirname(log_file),exist_ok=True)
    #获取日志器
    logger = logging.getLogger("StarDocs")
    #设置日志级别
    logger.setLevel(logging.INFO)
    #避免重复添加处理器
    if not logger.handlers:
        #创建文件处理器
        file_handler = logging.FileHandler(log_file,encoding='utf-8')
        file_handler.setLevel(logging.INFO)

        #创建控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)

        #创建日志格式
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        #为文件处理器设置格式
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)
    return logger

logger = setup_logger()

def process_data(data):
    logger.info("开始处理数据")
    if not data:
        logger.error("数据为空，无法处理")
        return None
    logger.info("数据处理完成")
    return data.upper()

def main():
    logger.info("程序启动")
    result = process_data("hello")
    if result:
        logger.info(f"处理结果{result}")
    else:
        logger.error("处理失败")
    logger.info("程序结束")

if __name__ == '__main__':
    main()