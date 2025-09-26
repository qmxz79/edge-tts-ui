# -*- coding: utf-8 -*-
import sys
import os
import requests
import json
import asyncio
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QPushButton, QLabel, QTextEdit, QFileDialog, QProgressBar, 
    QSplitter, QMessageBox, QGroupBox, QFormLayout, QLineEdit
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QFont, QIcon, QColor, QPalette
import pysrt
import re

# DeepSeek API配置
class DeepSeekConfig:
    # 默认API地址和模型
    API_URL = "https://api.deepseek.com/v1/chat/completions"
    MODEL_NAME = "deepseek-chat"
    API_KEY = ""

class SRTWorker(QThread):
    update_progress = pyqtSignal(int)
    correction_complete = pyqtSignal(str, str)
    error_occurred = pyqtSignal(str)

    def __init__(self, srt_path, api_key, api_url, model_name):
        super().__init__()
        self.srt_path = srt_path
        self.api_key = api_key or DeepSeekConfig.API_KEY
        self.api_url = api_url or DeepSeekConfig.API_URL
        self.model_name = model_name or DeepSeekConfig.MODEL_NAME

    def run(self):
        try:
            # 读取SRT文件
            subs = pysrt.open(self.srt_path, encoding='utf-8')
            total_subs = len(subs)
            
            # 提取所有字幕文本，保留时间戳信息
            srt_content = []
            for i, sub in enumerate(subs):
                srt_content.append({
                    'index': sub.index,
                    'start': str(sub.start),
                    'end': str(sub.end),
                    'text': sub.text
                })
                self.update_progress.emit(int((i + 1) * 30 / total_subs))  # 30%进度用于读取文件
            
            # 调用DeepSeek模型进行纠错
            corrected_subs = self.correct_with_deepseek(srt_content)
            
            # 生成校正后的SRT内容
            corrected_srt = self.generate_corrected_srt(corrected_subs)
            
            # 提取场景一致性分析
            scene_analysis = self.analyze_scene_consistency(corrected_subs)
            
            self.correction_complete.emit(corrected_srt, scene_analysis)
        except Exception as e:
            self.error_occurred.emit(f"处理SRT文件时出错: {str(e)}")
    
    def correct_with_deepseek(self, srt_content):
        try:
            # 构建提示词
            prompt = """你需要作为一个专业的字幕校对员，根据以下要求校对SRT字幕文件：

1. 语法和拼写纠错：修正所有语法错误、拼写错误和标点符号错误。
2. 语义一致性：确保整个字幕内容在语义上保持一致，特别是专业术语。
3. 场景连贯性：分析整个字幕内容，确保所有对话和描述与上下文场景保持一致。
4. 保持原意：在校对过程中，确保不改变原始字幕的意思。
5. 输出格式：请按照我提供的JSON格式输出校对后的结果，不要包含其他额外信息。

以下是需要校对的SRT字幕内容：\n"""
            
            # 添加字幕内容到提示词
            for i, sub in enumerate(srt_content):
                prompt += f"{sub['index']}. [{sub['start']}] --> [{sub['end']}] {sub['text']}\n"
            
            # 添加输出格式提示
            prompt += "\n请按照以下格式输出校对结果：\n{\"corrected_subs\": [\n{\"index\": 索引, \"start\": \"开始时间\", \"end\": \"结束时间\", \"text\": \"校对后的文本\"},\n...\n]}"
            
            # 发送请求到DeepSeek API
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }
            
            data = {
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": "你是一个专业的字幕校对员，擅长进行文本纠错和场景一致性分析。"},
                    {"role": "user", "content": prompt}
                ],
                "max_tokens": 4096
            }
            
            self.update_progress.emit(40)  # 40%进度
            
            response = requests.post(self.api_url, headers=headers, data=json.dumps(data))
            
            self.update_progress.emit(80)  # 80%进度
            
            # 解析响应
            if response.status_code == 200:
                response_data = response.json()
                corrected_data = json.loads(response_data['choices'][0]['message']['content'])
                return corrected_data['corrected_subs']
            else:
                raise Exception(f"DeepSeek API调用失败: {response.status_code}, {response.text}")
        except json.JSONDecodeError:
            raise Exception("DeepSeek API返回的JSON格式错误")
        except Exception as e:
            raise e
    
    def generate_corrected_srt(self, corrected_subs):
        # 创建新的SRT内容
        srt_lines = []
        for sub in corrected_subs:
            srt_lines.append(str(sub['index']))
            srt_lines.append(f"{sub['start']} --> {sub['end']}")
            srt_lines.append(sub['text'])
            srt_lines.append("")
        
        self.update_progress.emit(90)  # 90%进度
        
        return '\n'.join(srt_lines)
    
    def analyze_scene_consistency(self, corrected_subs):
        # 这里可以实现更复杂的场景一致性分析
        # 目前简单实现：检查是否有医学术语，并分析上下文是否一致
        medical_terms = ['医学', '医生', '病人', '治疗', '药物', '手术', '症状', '诊断']
        has_medical_terms = False
        inconsistent_parts = []
        
        # 检查是否有医学术语
        for i, sub in enumerate(corrected_subs):
            for term in medical_terms:
                if term in sub['text']:
                    has_medical_terms = True
                    break
            
        # 如果有医学术语，检查上下文是否一致
        if has_medical_terms:
            for i, sub in enumerate(corrected_subs):
                # 简单检查：如果字幕中提到了医学术语，但后面的字幕内容与医学无关
                is_medical_context = any(term in sub['text'] for term in medical_terms)
                if not is_medical_context:
                    # 检查前后文是否有医学术语
                    context_medical = False
                    # 检查前5句和后5句
                    for j in range(max(0, i-5), min(len(corrected_subs), i+6)):
                        if j != i and any(term in corrected_subs[j]['text'] for term in medical_terms):
                            context_medical = True
                            break
                    
                    if context_medical:
                        inconsistent_parts.append(f"索引 {sub['index']} 的内容可能与医学场景不一致")
        
        self.update_progress.emit(100)  # 100%进度
        
        if inconsistent_parts:
            return "\n".join(inconsistent_parts)
        else:
            return "场景一致性分析：未发现明显的场景不一致问题。"

class SRTCorrectorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.srt_path = None
        self.init_ui()
    
    def init_ui(self):
        # 设置窗口基本属性
        self.setWindowTitle('SRT文字内容校对纠错工具')
        self.setGeometry(100, 100, 1000, 700)
        
        # 设置全局字体
        font = QFont("SimHei", 10)
        QApplication.setFont(font)
        
        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主布局
        main_layout = QVBoxLayout(central_widget)
        
        # API设置区域
        api_group = QGroupBox("DeepSeek API设置")
        api_layout = QFormLayout()
        
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.api_key_input.setPlaceholderText("请输入DeepSeek API Key")
        
        self.api_url_input = QLineEdit(DeepSeekConfig.API_URL)
        self.model_name_input = QLineEdit(DeepSeekConfig.MODEL_NAME)
        
        api_layout.addRow("API Key:", self.api_key_input)
        api_layout.addRow("API URL:", self.api_url_input)
        api_layout.addRow("模型名称:", self.model_name_input)
        
        api_group.setLayout(api_layout)
        main_layout.addWidget(api_group)
        
        # 文件操作区域
        file_layout = QHBoxLayout()
        
        self.file_path_label = QLabel("未选择文件")
        self.file_path_label.setStyleSheet("color: #666;")
        self.file_path_label.setWordWrap(True)
        
        self.select_file_btn = QPushButton("选择SRT文件")
        self.select_file_btn.clicked.connect(self.select_file)
        self.select_file_btn.setFixedHeight(40)
        self.select_file_btn.setStyleSheet("background-color: #4CAF50; color: white; border-radius: 5px;")
        
        self.correct_btn = QPushButton("开始校对")
        self.correct_btn.clicked.connect(self.start_correction)
        self.correct_btn.setFixedHeight(40)
        self.correct_btn.setStyleSheet("background-color: #2196F3; color: white; border-radius: 5px;")
        self.correct_btn.setEnabled(False)
        
        self.save_btn = QPushButton("保存校正结果")
        self.save_btn.clicked.connect(self.save_corrected_file)
        self.save_btn.setFixedHeight(40)
        self.save_btn.setStyleSheet("background-color: #FF9800; color: white; border-radius: 5px;")
        self.save_btn.setEnabled(False)
        
        file_layout.addWidget(self.file_path_label, 1)
        file_layout.addWidget(self.select_file_btn)
        file_layout.addWidget(self.correct_btn)
        file_layout.addWidget(self.save_btn)
        
        main_layout.addLayout(file_layout)
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setStyleSheet("QProgressBar {border: 1px solid grey; border-radius: 5px; text-align: center;}"
                                      "QProgressBar::chunk {background-color: #4CAF50;}")
        main_layout.addWidget(self.progress_bar)
        
        # 文本显示区域
        splitter = QSplitter(Qt.Vertical)
        
        # 原始文本区域
        original_group = QGroupBox("原始SRT内容")
        original_layout = QVBoxLayout()
        self.original_text_edit = QTextEdit()
        self.original_text_edit.setReadOnly(True)
        self.original_text_edit.setStyleSheet("background-color: #f5f5f5;")
        original_layout.addWidget(self.original_text_edit)
        original_group.setLayout(original_layout)
        
        # 校正后文本区域
        corrected_group = QGroupBox("校正后SRT内容")
        corrected_layout = QVBoxLayout()
        self.corrected_text_edit = QTextEdit()
        self.corrected_text_edit.setReadOnly(True)
        self.corrected_text_edit.setStyleSheet("background-color: #f0f8ff;")
        corrected_layout.addWidget(self.corrected_text_edit)
        corrected_group.setLayout(corrected_layout)
        
        # 场景分析区域
        analysis_group = QGroupBox("场景一致性分析")
        analysis_layout = QVBoxLayout()
        self.analysis_text_edit = QTextEdit()
        self.analysis_text_edit.setReadOnly(True)
        self.analysis_text_edit.setStyleSheet("background-color: #fff8dc;")
        analysis_layout.addWidget(self.analysis_text_edit)
        analysis_group.setLayout(analysis_layout)
        
        splitter.addWidget(original_group)
        splitter.addWidget(corrected_group)
        splitter.addWidget(analysis_group)
        
        # 设置分割器的初始大小
        splitter.setSizes([200, 200, 150])
        
        main_layout.addWidget(splitter, 1)
        
        # 状态栏显示
        self.statusBar().showMessage("就绪")
    
    def select_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择SRT文件", "", "SRT文件 (*.srt);;所有文件 (*)"
        )
        
        if file_path:
            self.srt_path = file_path
            self.file_path_label.setText(os.path.basename(file_path))
            self.correct_btn.setEnabled(True)
            self.save_btn.setEnabled(False)
            
            # 显示原始SRT内容
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    self.original_text_edit.setText(f.read())
            except Exception as e:
                QMessageBox.critical(self, "错误", f"无法读取文件: {str(e)}")
            
            # 清空之前的校正结果
            self.corrected_text_edit.clear()
            self.analysis_text_edit.clear()
            
            self.statusBar().showMessage(f"已选择文件: {os.path.basename(file_path)}")
    
    def start_correction(self):
        if not self.srt_path:
            QMessageBox.warning(self, "警告", "请先选择SRT文件")
            return
        
        if not self.api_key_input.text():
            QMessageBox.warning(self, "警告", "请输入DeepSeek API Key")
            return
        
        # 禁用按钮
        self.select_file_btn.setEnabled(False)
        self.correct_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        
        # 重置进度条
        self.progress_bar.setValue(0)
        
        # 创建并启动工作线程
        self.worker = SRTWorker(
            self.srt_path,
            self.api_key_input.text(),
            self.api_url_input.text(),
            self.model_name_input.text()
        )
        self.worker.update_progress.connect(self.update_progress_bar)
        self.worker.correction_complete.connect(self.on_correction_complete)
        self.worker.error_occurred.connect(self.on_error_occurred)
        self.worker.start()
        
        self.statusBar().showMessage("正在进行字幕校对，请稍候...")
    
    def update_progress_bar(self, value):
        self.progress_bar.setValue(value)
    
    def on_correction_complete(self, corrected_srt, scene_analysis):
        # 显示校正结果
        self.corrected_text_edit.setText(corrected_srt)
        self.analysis_text_edit.setText(scene_analysis)
        
        # 启用按钮
        self.select_file_btn.setEnabled(True)
        self.correct_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        
        self.statusBar().showMessage("字幕校对完成")
        QMessageBox.information(self, "完成", "字幕校对已完成")
    
    def on_error_occurred(self, error_msg):
        # 启用按钮
        self.select_file_btn.setEnabled(True)
        self.correct_btn.setEnabled(True)
        
        self.statusBar().showMessage("校对失败")
        QMessageBox.critical(self, "错误", error_msg)
    
    def save_corrected_file(self):
        if not self.corrected_text_edit.toPlainText():
            QMessageBox.warning(self, "警告", "没有校正结果可以保存")
            return
        
        # 获取原始文件名和路径
        original_dir = os.path.dirname(self.srt_path)
        original_filename = os.path.basename(self.srt_path)
        base_name, ext = os.path.splitext(original_filename)
        default_filename = f"{base_name}_corrected{ext}"
        
        # 打开保存对话框
        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存校正后的SRT文件", 
            os.path.join(original_dir, default_filename), 
            "SRT文件 (*.srt);;所有文件 (*)"
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(self.corrected_text_edit.toPlainText())
                QMessageBox.information(self, "成功", f"校正后的文件已保存到:\n{file_path}")
                self.statusBar().showMessage(f"已保存文件: {os.path.basename(file_path)}")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"保存文件时出错: {str(e)}")

# 主函数
if __name__ == "__main__":
    app = QApplication(sys.argv)
    # 设置应用程序样式
    app.setStyle("Fusion")
    
    # 设置主题颜色
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(240, 240, 240))
    palette.setColor(QPalette.WindowText, QColor(0, 0, 0))
    palette.setColor(QPalette.Base, QColor(255, 255, 255))
    palette.setColor(QPalette.AlternateBase, QColor(240, 240, 240))
    palette.setColor(QPalette.ToolTipBase, QColor(255, 255, 255))
    palette.setColor(QPalette.ToolTipText, QColor(0, 0, 0))
    palette.setColor(QPalette.Text, QColor(0, 0, 0))
    palette.setColor(QPalette.Button, QColor(240, 240, 240))
    palette.setColor(QPalette.ButtonText, QColor(0, 0, 0))
    palette.setColor(QPalette.BrightText, QColor(255, 0, 0))
    palette.setColor(QPalette.Link, QColor(42, 130, 218))
    palette.setColor(QPalette.Highlight, QColor(42, 130, 218))
    palette.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    app.setPalette(palette)
    
    window = SRTCorrectorApp()
    window.show()
    sys.exit(app.exec_())