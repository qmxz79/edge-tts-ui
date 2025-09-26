# -*- coding: utf-8 -*-
import sys
import os
import re
import asyncio
from PyQt5.QtWidgets import QApplication, QWidget, QVBoxLayout, QTextEdit, QPushButton, QLabel, QComboBox, QHBoxLayout, QSlider
from PyQt5.QtCore import pyqtSlot, QThread, pyqtSignal, Qt, QUrl
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
import edge_tts
import subprocess
from PyQt5.QtGui import QFont
import lameenc
from PyQt5.QtCore import QTimer
import pysrt  # 导入 pysrt 库，用于处理字幕文件

OUTPUT_FILE = "output.mp3"
DEFAULT_VOICE = {
    'Yunyang-云扬': 'zh-CN-YunyangNeural',
    'Xiaoxiao-晓晓': 'zh-CN-XiaoxiaoNeural',
    'Xiaoyi-晓伊': 'zh-CN-XiaoyiNeural',
    'Yunjian-云健': 'zh-CN-YunjianNeural',
    'Yunxi-云希': 'zh-CN-YunxiNeural',
    'Yunxia-云夏': 'zh-CN-YunxiaNeural',
    'liaoning-Xiaobei-晓北辽宁': 'zh-CN-liaoning-XiaobeiNeural',
    'shaanxi-Xiaoni-陕西晓妮': 'zh-CN-shaanxi-XiaoniNeural'
}

MAX_SEGMENT_LENGTH = 1000  # 设置每个文本段的最大长度

async def process_segment(segment, voice, rate, volume):
    if re.match(r'\{pause=\d+\}', segment):
        pause_duration = int(re.search(r'\d+', segment).group())
        silence_bytes = await asyncio.to_thread(generate_silence, pause_duration)  # 转换为毫秒
        return silence_bytes
    else:
        # 简化速率和音量的格式化
        rate_str = f"+{rate}%" if rate >= 0 else f"{rate}%"
        volume_str = f"+{volume}%" if volume >= 0 else f"{volume}%"
        communicate = edge_tts.Communicate(segment, voice, rate=rate_str, volume=volume_str)
        segment_audio = b''
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                segment_audio += chunk["data"]
        return segment_audio

async def run_tts(text, voice, rate, volume, finished_callback):
    segments = re.split(r'(\{pause=\d+\})', text)
    combined_audio = b''
    try:
        for segment in segments:
            if not segment:
                continue
            if re.match(r'\{pause=\d+\}', segment):
                pause_duration = int(re.search(r'\d+', segment).group())
                silence = await asyncio.to_thread(generate_silence, pause_duration)
                combined_audio += silence
            else:
                # 按最大长度分段处理
                sub_segments = [segment[i:i+MAX_SEGMENT_LENGTH] for i in range(0, len(segment), MAX_SEGMENT_LENGTH)]
                for sub_segment in sub_segments:
                    segment_audio = await process_segment(sub_segment, voice, rate, volume)
                    combined_audio += segment_audio

        with open(OUTPUT_FILE, "wb") as f:
            f.write(combined_audio)

    except Exception as e:
        finished_callback(f"出现意外错误：{e}")
        return

    finished_callback("语音生成完毕！")

def generate_silence(duration_ms, sample_rate=24000, bit_depth=16):
    try:
        # 计算需要多少帧来达到所需的静音时长
        num_frames = int(sample_rate * duration_ms / 1000)

        # 创建一个静音音频帧（单声道，指定位深度）
        silent_frame = b'\x00' * (bit_depth // 8) * num_frames

        # 使用 lameenc 编码器将静音数据编码为 MP3
        encoder = lameenc.Encoder()
        encoder.set_channels(1)  # 单声道
        encoder.set_in_sample_rate(sample_rate)
        encoder.set_bit_rate(128)
        encoder.set_out_sample_rate(sample_rate)
        encoder.set_quality(2)  # 2 是高质量的设置

        mp3_data = encoder.encode(silent_frame)
        mp3_data += encoder.flush()

        return mp3_data
    except Exception as e:
        print(f"生成静音音频时出错: {e}")
        return b''

class TTSWorker(QThread):
    finished = pyqtSignal(str)

    def __init__(self, text, voice, rate, volume):
        super().__init__()
        self.text = text
        self.voice = voice
        self.rate = rate
        self.volume = volume

    def run(self):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(run_tts(self.text, self.voice, self.rate, self.volume, self.finished.emit))
        except Exception as e:
            self.finished.emit(f"语音生成线程出错: {e}")

class TTSApp(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle('文字转语音工具')
        self.setGeometry(300, 300, 1000, 800)
        self.last_pause_insertion_position = -1  # 初始化属性
        self.animation_index = 0  # 初始化动画索引
        self.player = QMediaPlayer()  # 创建音频播放器
        self.play_button_style = None  # 初始化播放按钮样式
        self.srt_file_path = None  # 新增属性，用于保存 SRT 文件路径
        self.setupUI()

    def setupUI(self):
        # 正确创建 QVBoxLayout 实例
        self.layout = QVBoxLayout(self)

        # 设置整体字体
        font = QFont('Arial', 14)
        self.setFont(font)
        self.player.error.connect(self.handle_error)


        # 创建界面元素
        #self.layout = QVBoxLayout(self)
        self.text_input = QTextEdit()
        self.text_input.setPlaceholderText("请输入文字...")
        self.layout.addWidget(self.text_input)

        self.voice_dropdown = QComboBox()
        #self.voice_dropdown.addItems(DEFAULT_VOICE)
        self.voice_dropdown.addItems(list(DEFAULT_VOICE.keys())) 
        self.layout.addWidget(self.voice_dropdown)
        

        self.button_layout = QHBoxLayout()
        self.layout.addLayout(self.button_layout)

        # 设置按钮样式
        button_style = """
            QPushButton {
                background-color: #4CAF50;
                border: none;
                color: white;
                padding: 10px 20px;
                text-align: center;
                text-decoration: none;
                font-size: 16px;
                margin: 4px 2px;
                border-radius: 10px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:disabled {
                background-color: #ccc;
                color: #666;
            }
        """

        # 添加语速滑块和标签
        self.rate_slider = QSlider(Qt.Horizontal)
        self.rate_slider.setRange(-100, 100)
        self.rate_slider.setValue(0)
        self.rate_label = QLabel('语速增减（0）')
        self.layout.addWidget(self.rate_label)
        self.layout.addWidget(self.rate_slider)
        self.rate_slider.valueChanged.connect(self.update_rate_label)

        # 添加音调滑块和标签，修正标签文本为"音量增减"
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(-100, 100)
        self.volume_slider.setValue(0)
        self.volume_label = QLabel('音量增减（0）')  # 修正标签文本
        self.layout.addWidget(self.volume_label)
        self.layout.addWidget(self.volume_slider)
        self.volume_slider.valueChanged.connect(self.update_volume_label)

        
        # 插入停顿按钮
        self.insert_pause_button = QPushButton('插入停顿')
        self.insert_pause_button.setStyleSheet(button_style)
        self.insert_pause_button.clicked.connect(self.insert_pause)
        self.button_layout.addWidget(self.insert_pause_button)

        # 新增导入 SRT 文件按钮
        self.import_srt_button = QPushButton('导入 SRT 文件')
        self.import_srt_button.setStyleSheet(button_style)
        self.import_srt_button.clicked.connect(self.import_srt_file)
        self.button_layout.addWidget(self.import_srt_button)

        # 新增另存为按钮
        self.save_as_button = QPushButton('另存为')
        self.save_as_button.setStyleSheet(button_style)
        self.save_as_button.clicked.connect(self.save_as)
        self.button_layout.addWidget(self.save_as_button)

        # 生成按钮
        self.generate_button = QPushButton('生成')
        self.generate_button.setStyleSheet(button_style)
        self.generate_button.clicked.connect(self.start_tts)
        self.button_layout.addWidget(self.generate_button)

        # 试听按钮
        self.play_button = QPushButton('试听')
        self.play_button.setStyleSheet(button_style)
        self.play_button.clicked.connect(self.toggleAudioPlay)
        self.button_layout.addWidget(self.play_button)

        

        # 打开文件位置按钮
        self.open_file_button = QPushButton('打开文件位置')
        self.open_file_button.setStyleSheet(button_style)
        self.open_file_button.clicked.connect(self.open_file_location)
        self.button_layout.addWidget(self.open_file_button)
        

        # 创建状态标签并添加到布局中
        self.status_label = QLabel('')
        self.layout.addWidget(self.status_label)

        # 初始化进度条并连接到相应的槽函数
        self.slider = QSlider(Qt.Horizontal)
        self.slider.sliderPressed.connect(self.slider_pressed)
        self.slider.sliderReleased.connect(self.slider_released)
        self.layout.addWidget(self.slider)

        self.userIsInteracting = False  # 添加一个标志来跟踪用户交互
        self.slider.sliderPressed.connect(lambda: setattr(self, 'userIsInteracting', True))
        self.slider.sliderReleased.connect(lambda: setattr(self, 'userIsInteracting', False))

        # 创建音频时间标签
        self.start_time_label = QLabel("00:00")
        self.end_time_label = QLabel("00:00")

        # 创建包含时间标签和进度条的水平布局
        self.progress_layout = QHBoxLayout()
        self.progress_layout.addWidget(self.start_time_label)
        self.progress_layout.addWidget(self.slider)
        self.progress_layout.addWidget(self.end_time_label)

        # 将进度条布局添加到垂直布局中
        self.layout.addLayout(self.progress_layout)

        # 初始化定时器
        self.animation_timer = QTimer(self)
        self.animation_timer.timeout.connect(self.update_status_animation)
    
    def update_status_animation(self):
        # 简单的动画效果，显示正在处理中
        self.animation_index = (self.animation_index + 1) % 4
        animation_chars = ["  ", ". ", "..", "..."]
        self.status_label.setText(f"正在生成语音{animation_chars[self.animation_index]}")
    
    def unload_and_remove_old_audio(self):
        # 卸载当前正在播放的音频
        if self.player.mediaStatus() != QMediaPlayer.NoMedia:
            self.player.stop()
            self.player.setMedia(QMediaContent())
        
        # 尝试删除旧的音频文件
        if os.path.exists(OUTPUT_FILE):
            try:
                os.remove(OUTPUT_FILE)
            except Exception as e:
                # 如果文件正在被使用，无法删除，记录错误但继续
                print(f"无法删除旧文件: {e}")

        # 连接播放器信号
        self.player.durationChanged.connect(self.duration_changed)
        self.player.positionChanged.connect(self.position_changed)

        self.player.mediaStatusChanged.connect(self.media_status_changed)
        self.player.stateChanged.connect(self.handle_play_state_change)

    # 创建更新标签的槽函数
    def update_rate_label(self, value):
        self.rate_label.setText(f'语速增减（{value}）')

    def update_volume_label(self, value):
        self.volume_label.setText(f'音量增减（{value}）')
    def handle_error(self):
        self.status_label.setText("播放器错误:"+self.player.errorString())

    def set_position(self, position):
        # 当用户正在拖动滑块时，不要更新播放器的位置
        if not self.userIsInteracting:
            #print(f"设置播放位置: {position}")  # 调试信息
            self.player.setPosition(position)
    def slider_pressed(self):
        self.userIsInteracting = True

    def slider_released(self):
        self.userIsInteracting = False
        # 当用户释放滑块时，根据滑块的位置更新播放位置
        self.set_position(self.slider.value())
    @pyqtSlot(QMediaPlayer.State)
    def handle_play_state_change(self, state):
        if state == QMediaPlayer.PlayingState:
            # 播放中，将试听按钮文本设置为"停止"，禁用其他按钮
            self.play_button.setText("停止")
            self.enableButtons(False)
        else:
            # 非播放状态，将试听按钮文本设置为"试听"，启用其他按钮
            self.play_button.setText("试听")
            self.enableButtons(True)
    @pyqtSlot()
    def playAudio(self):
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.play_button.setText("试听")
            self.play_button.setProperty('playing', False)
            if self.play_button_style:
                self.play_button.setStyleSheet(self.play_button_style)
            # 启用其他按钮
            self.enableButtons(True)
        else:
                self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(OUTPUT_FILE))))
        self.player.play()
        self.play_button.setText("停止")
        self.play_button.setProperty('playing', True)
        self.play_button.setStyleSheet(self.play_button_style)
        # 禁用其他按钮
        self.enableButtons(False)

    @pyqtSlot()
    def toggleAudioPlay(self):
        if self.player.state() == QMediaPlayer.PlayingState:
            self.player.stop()  # 停止播放
        else:
            if self.player.mediaStatus() in [QMediaPlayer.NoMedia, QMediaPlayer.LoadedMedia]:
                self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(OUTPUT_FILE))))
            self.player.play()  # 开始播放

    def enableButtons(self, enable):
        # 启用或禁用其他按钮
        self.generate_button.setEnabled(enable)
        self.insert_pause_button.setEnabled(enable)
        self.open_file_button.setEnabled(enable)

    def position_changed(self, position):
        # 更新当前播放时间
        self.start_time_label.setText(self.format_time(position))
        if not self.userIsInteracting:
            self.slider.blockSignals(True)  # 阻止信号发送，以避免循环调用
            self.slider.setValue(position)
            self.slider.blockSignals(False)  # 重新启用信号


    def media_status_changed(self, status):
        if status == QMediaPlayer.EndOfMedia:
            # 这里可以选择是否重置播放器到起始位置
            #self.player.setPosition(0)
            # 或者可以选择保持当前位置不变
            pass
    def duration_changed(self, duration):
        # 更新进度条范围和结束时间
        self.slider.setRange(0, duration)
        self.end_time_label.setText(self.format_time(duration))
    def format_time(self, milliseconds):
        seconds = milliseconds // 1000
        minutes = seconds // 60
        seconds %= 60
        return f"{minutes:02d}:{seconds:02d}"

    def set_position(self, position):
        # 检查是否是用户交互导致的位置改变
        if not self.userIsInteracting:
            # 直接设置播放器位置并播放
            self.player.setPosition(position)
            if self.player.state() != QMediaPlayer.PlayingState:
                self.player.play()
    def slider_pressed(self):
        self.userIsInteracting = True

    def slider_released(self):
        self.userIsInteracting = False
        self.set_position(self.slider.value())

    def styleDropdown(self, dropdown):
        dropdown.setStyleSheet("""
            QComboBox {
                height: 40px;  /* Increase the height */
                border: 1px solid gray;
                border-radius: 5px;
                padding: 1px 18px 1px 3px;  /* Adjust padding for text alignment */
                min-width: 6em;
            }

            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 40px;   /* Match height for a square button */
                border-left-width: 1px;
                border-left-color: darkgray;
                border-left-style: solid; /* just a single line */
                border-top-right-radius: 3px; /* same radius as the QComboBox */
                border-bottom-right-radius: 3px;
            }

            QComboBox::down-arrow {
                image: url(/path/to/your/icon.png);  /* Path to your down-arrow icon */
            }

            QComboBox QAbstractItemView {
                border: 2px solid darkgray;
                selection-background-color: lightgray;
            }
        """)
    @pyqtSlot()
    def start_tts(self):
        text = self.text_input.toPlainText()
        selected_voice_name = self.voice_dropdown.currentText()
        voice_id = DEFAULT_VOICE.get(selected_voice_name)  # 获取语音 ID，如果找不到则使用默认值
        rate = self.rate_slider.value()
        volume = self.volume_slider.value()

        if text.strip() == "":
            self.status_label.setText("请输入一些文本！")
            return

        # 根据 SRT 文件路径设置输出文件路径
        if self.srt_file_path:
            global OUTPUT_FILE
            srt_dir = os.path.dirname(self.srt_file_path)
            srt_name = os.path.splitext(os.path.basename(self.srt_file_path))[0]
            OUTPUT_FILE = os.path.join(srt_dir, f"{srt_name}.mp3")

        # 在生成新的语音文件之前，卸载并尝试删除旧文件
        self.unload_and_remove_old_audio()

        # 禁用所有按钮
        self.generate_button.setDisabled(True)
        self.insert_pause_button.setDisabled(True)
        self.open_file_button.setDisabled(True)
        self.play_button.setDisabled(True)
        self.save_as_button.setDisabled(True)  # 禁用另存为按钮

        # 开始动画
        self.animation_index = 0
        self.animation_timer.start(500)

        self.tts_thread = TTSWorker(text, voice_id, rate, volume)
        self.tts_thread.finished.connect(self.tts_finished)
        self.tts_thread.start()

    def save_as(self):
        from PyQt5.QtWidgets import QFileDialog
        file_path, _ = QFileDialog.getSaveFileName(self, '另存为', '', 'MP3 文件 (*.mp3)')
        if file_path:
            try:
                if os.path.exists(OUTPUT_FILE):
                    with open(OUTPUT_FILE, 'rb') as src_file:
                        data = src_file.read()
                    with open(file_path, 'wb') as dst_file:
                        dst_file.write(data)
                    self.status_label.setText("文件另存为成功！")
                else:
                    self.status_label.setText("没有可另存的文件，请先生成语音！")
            except Exception as e:
                self.status_label.setText(f"另存为出错: {str(e)}")

    @pyqtSlot(str)
    def tts_finished(self, message):
        # 停止动画
        self.animation_timer.stop()

        # 启用所有按钮
        self.generate_button.setDisabled(False)
        self.insert_pause_button.setDisabled(False)
        self.open_file_button.setDisabled(False)
        self.play_button.setDisabled(False)
        self.save_as_button.setDisabled(False)  # 启用另存为按钮
        self.status_label.setText(message)
        # 设置播放器的媒体源为新生成的音频文件
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(OUTPUT_FILE))))
        self.player.durationChanged.emit(self.player.duration())  # 触发 durationChanged 信号以更新时间
    @pyqtSlot()
    def insert_pause(self):
        pause_text = "{pause=1000}"
        cursor = self.text_input.textCursor()
        cursor_position = cursor.position()

        # 如果在同一位置尝试再次插入停顿
        if cursor_position == self.last_pause_insertion_position:
            self.status_label.setText("已经有一个停顿了，不允许插入多个停顿。")
        else:
            # 重置状态标签
            self.status_label.clear()

            # 获取当前光标位置前后的文本
            text = self.text_input.toPlainText()
            text_before = text[:cursor_position]
            text_after = text[cursor_position:]

            # 检查当前插入点前后是否已有停顿标记
            if not text_before.endswith(pause_text) and not text_after.startswith(pause_text):
                cursor.insertText(pause_text)
                self.text_input.setTextCursor(cursor)

            # 更新最后一次尝试插入停顿的位置
            self.last_pause_insertion_position = cursor_position

    @pyqtSlot()
    def open_file_location(self):
        file_path = os.path.abspath(OUTPUT_FILE)
        folder_path = os.path.dirname(file_path)
        self.status_label.setText(folder_path)
        try:
            if sys.platform.startswith('darwin'):  # macOS
                subprocess.run(['open', folder_path], check=True)
            elif sys.platform.startswith('win32'):  # Windows
                os.startfile(folder_path)
            else:
                # 可以为其他操作系统添加更多选项，或显示不支持的消息
                self.status_label.setText("此操作系统不支持打开文件位置。")
        except Exception as e:
            self.status_label.setText("无法打开文件位置：" + str(e))
    def import_srt_file(self):
        from PyQt5.QtWidgets import QFileDialog
        file_path, _ = QFileDialog.getOpenFileName(self, '选择 SRT 文件', '', 'SRT 文件 (*.srt)')
        if file_path:
            self.srt_file_path = file_path  # 保存 SRT 文件路径
            try:
                subs = pysrt.open(file_path, encoding='utf-8')
                processed_text = ""
                prev_end = 0
                for sub in subs:
                    # 计算前一个字幕结束到当前字幕开始的停顿时间（毫秒）
                    # pysrt 的时间格式是 00:00:00,000
                    # 转换为秒
                    sub_start_seconds = sub.start.hours * 3600 + sub.start.minutes * 60 + sub.start.seconds + sub.start.milliseconds / 1000
                    pause_duration = int((sub_start_seconds - prev_end) * 1000)
                    if pause_duration > 0:
                        processed_text += f"{{pause={pause_duration}}}"
                    processed_text += sub.text
                    # 转换结束时间为秒
                    prev_end = sub.end.hours * 3600 + sub.end.minutes * 60 + sub.end.seconds + sub.end.milliseconds / 1000

                self.text_input.setPlainText(processed_text)
                self.status_label.setText("SRT 文件导入成功！")
            except Exception as e:
                self.status_label.setText(f"导入 SRT 文件出错: {str(e)}")

    @pyqtSlot(str)
    def tts_finished(self, message):
        # 停止动画
        self.animation_timer.stop()

        # 启用所有按钮
        self.generate_button.setDisabled(False)
        self.insert_pause_button.setDisabled(False)
        self.open_file_button.setDisabled(False)
        self.play_button.setDisabled(False)
        self.save_as_button.setDisabled(False)  # 启用另存为按钮
        self.status_label.setText(message)
        # 设置播放器的媒体源为新生成的音频文件
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(OUTPUT_FILE))))
        self.player.durationChanged.emit(self.player.duration())  # 触发 durationChanged 信号以更新时间

# 添加主函数来启动应用程序
if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = TTSApp()
    window.show()
    sys.exit(app.exec_())