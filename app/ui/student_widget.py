# app/ui/student_widget.py - COMPLETE FIXED VERSION
# ============================================================
# Student home dashboard -- personalized welcome screen
# ============================================================
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QGroupBox, QGridLayout, QFrame,
    QComboBox, QTextEdit, QMessageBox, QScrollArea, QProgressBar
)
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QFont
import httpx
import datetime
import os

API_BASE = 'http://127.0.0.1:8000/api'


class StatCard(QFrame):
    '''A colored card widget showing a single stat (XP, streak, level)'''
    def __init__(self, title: str, value: str, color: str):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumHeight(80)
        self.setStyleSheet(f'''
            background:{color}; 
            border-radius:12px; 
            padding:10px;
        ''')

        layout = QVBoxLayout(self)
        layout.setSpacing(5)

        self.value_label = QLabel(value)
        self.value_label.setFont(QFont('Segoe UI', 20, QFont.Weight.Bold))
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value_label.setStyleSheet('color:white;')

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setStyleSheet('color:rgba(255,255,255,0.85); font-size:11px;')

        layout.addWidget(self.value_label)
        layout.addWidget(title_label)

    def update_value(self, new_value: str):
        self.value_label.setText(new_value)


class ChatWorker(QThread):
    '''Background thread for sending chat messages with 15 MINUTE timeout'''
    response_received = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    
    def __init__(self, question: str, grade: str, subject: str, student_id: int = None):
        super().__init__()
        self.question = question
        self.grade = grade
        self.subject = subject
        self.student_id = student_id
        
    def run(self):
        try:
            # Set timeout to 900 seconds (15 minutes)
            with httpx.Client(timeout=900.0) as client:
                payload = {
                    "question": self.question,
                    "grade": self.grade,
                    "subject": self.subject,
                    "student_id": self.student_id
                }
                
                # Send request
                start_time = datetime.datetime.now()
                response = client.post(f'{API_BASE}/chat/ask', json=payload)
                elapsed = (datetime.datetime.now() - start_time).total_seconds()
                
                if response.status_code == 200:
                    data = response.json()
                    self.response_received.emit(f"[Response time: {elapsed:.1f} seconds]\n\n{data.get('answer', 'No answer received')}")
                else:
                    self.error_occurred.emit(f"Server error: {response.status_code}")
        except httpx.TimeoutException:
            self.error_occurred.emit("Request timed out after 15 minutes. The AI model is still processing.")
        except Exception as e:
            self.error_occurred.emit(f"Connection error: {str(e)}")


class StudentWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.student_id = None
        self.student_name = 'Student'
        self.chat_worker = None
        self._build_ui()
        self._load_available_grades()

    def _build_ui(self):
        # Main layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # Create scroll area
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
                background-color: #f5f5f5;
            }
            QScrollBar:vertical {
                border: none;
                background: #f0f0f0;
                width: 10px;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical {
                background: #c0c0c0;
                border-radius: 5px;
                min-height: 20px;
            }
            QScrollBar::handle:vertical:hover {
                background: #a0a0a0;
            }
        """)
        
        # Container widget for scroll area content
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setSpacing(20)
        container_layout.setContentsMargins(20, 20, 20, 20)
        
        # ========== WELCOME HEADER ==========
        self.welcome_label = QLabel('Welcome back, Student!')
        self.welcome_label.setFont(QFont('Segoe UI', 20, QFont.Weight.Bold))
        self.welcome_label.setStyleSheet('color: #1B3A5C; margin-bottom: 5px;')
        container_layout.addWidget(self.welcome_label)

        # Date and time
        self.date_label = QLabel()
        self.date_label.setStyleSheet('color: #7F8C8D; font-size:13px; margin-bottom: 10px;')
        self._update_datetime()
        timer = QTimer(self)
        timer.timeout.connect(self._update_datetime)
        timer.start(60000)
        container_layout.addWidget(self.date_label)

        # ========== GRADE & SUBJECT SELECTION ==========
        selection_group = QGroupBox("📚 Select Your Learning Path")
        selection_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #4CAF50;
                border-radius: 12px;
                margin-top: 10px;
                padding-top: 15px;
                background-color: white;
                font-size: 13px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 10px 0 10px;
                color: #2E7D32;
            }
        """)
        
        selection_group_layout = QVBoxLayout()
        selection_group_layout.setSpacing(15)
        
        # Dropdowns row
        dropdowns_layout = QHBoxLayout()
        dropdowns_layout.setSpacing(20)
        
        # Grade
        grade_widget = QWidget()
        grade_layout = QVBoxLayout(grade_widget)
        grade_layout.setContentsMargins(0, 0, 0, 0)
        grade_label = QLabel("🎓 Grade")
        grade_label.setStyleSheet("font-weight: bold; color: #333; font-size: 12px; margin-bottom: 5px;")
        self.grade_combo = QComboBox()
        self.grade_combo.setMinimumWidth(200)
        self.grade_combo.setMaximumHeight(40)
        self.grade_combo.setStyleSheet("""
            QComboBox {
                padding: 8px 12px;
                border: 1px solid #ddd;
                border-radius: 8px;
                background-color: white;
                font-size: 13px;
            }
            QComboBox:hover {
                border-color: #4CAF50;
            }
        """)
        self.grade_combo.currentTextChanged.connect(self.on_grade_changed)
        grade_layout.addWidget(grade_label)
        grade_layout.addWidget(self.grade_combo)
        
        # Subject
        subject_widget = QWidget()
        subject_layout = QVBoxLayout(subject_widget)
        subject_layout.setContentsMargins(0, 0, 0, 0)
        subject_label = QLabel("📖 Subject")
        subject_label.setStyleSheet("font-weight: bold; color: #333; font-size: 12px; margin-bottom: 5px;")
        self.subject_combo = QComboBox()
        self.subject_combo.setMinimumWidth(200)
        self.subject_combo.setMaximumHeight(40)
        self.subject_combo.setStyleSheet("""
            QComboBox {
                padding: 8px 12px;
                border: 1px solid #ddd;
                border-radius: 8px;
                background-color: white;
                font-size: 13px;
            }
            QComboBox:hover {
                border-color: #4CAF50;
            }
        """)
        subject_layout.addWidget(subject_label)
        subject_layout.addWidget(self.subject_combo)
        
        dropdowns_layout.addWidget(grade_widget)
        dropdowns_layout.addWidget(subject_widget)
        dropdowns_layout.addStretch()
        
        # Status
        self.selection_status = QLabel("⚠️ Please select a grade and subject to start")
        self.selection_status.setStyleSheet("""
            color: #E65100; 
            font-size: 12px; 
            padding: 8px; 
            background-color: #FFF3E0; 
            border-radius: 6px;
        """)
        
        selection_group_layout.addLayout(dropdowns_layout)
        selection_group_layout.addWidget(self.selection_status)
        selection_group.setLayout(selection_group_layout)
        container_layout.addWidget(selection_group)

        # ========== AI CHAT SECTION ==========
        chat_group = QGroupBox("🤖 AI Tutor Chat")
        chat_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 1px solid #e0e0e0;
                border-radius: 12px;
                margin-top: 10px;
                padding-top: 15px;
                background-color: white;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 10px 0 10px;
            }
        """)
        
        chat_layout = QVBoxLayout()
        chat_layout.setSpacing(12)
        
        # Chat display
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setMinimumHeight(350)
        self.chat_display.setMaximumHeight(450)
        self.chat_display.setStyleSheet("""
            QTextEdit {
                border: 1px solid #e0e0e0;
                border-radius: 8px;
                padding: 12px;
                background-color: #fafafa;
                font-size: 13px;
                font-family: 'Segoe UI', Arial;
                line-height: 1.6;
            }
        """)
        
        # Welcome message
        self.chat_display.append("👋 <b>Welcome to VIDYA AI Tutor!</b>")
        self.chat_display.append("Select a grade and subject above, then ask me any question about your studies.")
        self.chat_display.append("")
        self.chat_display.append("⏱️ <b>IMPORTANT:</b> First response takes 5-6 minutes as the AI loads into memory.")
        self.chat_display.append("   Subsequent responses will take 15-20 seconds.")
        self.chat_display.append("   Please be patient - the system is working correctly!\n")
        
        chat_layout.addWidget(self.chat_display)
        
        # Progress bar for waiting indicator
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #ddd;
                border-radius: 5px;
                text-align: center;
                height: 20px;
            }
            QProgressBar::chunk {
                background-color: #4CAF50;
                border-radius: 5px;
            }
        """)
        chat_layout.addWidget(self.progress_bar)
        
        # Input area
        input_layout = QHBoxLayout()
        input_layout.setSpacing(10)
        
        self.question_input = QTextEdit()
        self.question_input.setPlaceholderText("Type your question here... (e.g., 'What is the first lesson?')")
        self.question_input.setMaximumHeight(80)
        self.question_input.setStyleSheet("""
            QTextEdit {
                border: 1px solid #ddd;
                border-radius: 8px;
                padding: 10px;
                font-size: 13px;
                background-color: white;
            }
            QTextEdit:focus {
                border-color: #4CAF50;
            }
        """)
        input_layout.addWidget(self.question_input)
        
        # Button layout
        button_layout = QVBoxLayout()
        
        self.send_btn = QPushButton("📤 Send Message")
        self.send_btn.setMinimumHeight(40)
        self.send_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border: none;
                padding: 8px 20px;
                border-radius: 8px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:disabled {
                background-color: #cccccc;
            }
        """)
        self.send_btn.clicked.connect(self.send_question)
        button_layout.addWidget(self.send_btn)
        
        clear_btn = QPushButton("🗑️ Clear")
        clear_btn.setMinimumHeight(40)
        clear_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                padding: 8px 20px;
                border-radius: 8px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #d32f2f;
            }
        """)
        clear_btn.clicked.connect(self.clear_chat)
        button_layout.addWidget(clear_btn)
        
        input_layout.addLayout(button_layout)
        chat_layout.addLayout(input_layout)
        
        chat_group.setLayout(chat_layout)
        container_layout.addWidget(chat_group)

        # ========== STATS ROW ==========
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(15)
        
        self.xp_card = StatCard('Total XP', '0', '#2196F3')
        self.level_card = StatCard('Level', '1', '#4CAF50')
        self.streak_card = StatCard('Study Streak', '0 days', '#FF9800')
        
        stats_layout.addWidget(self.xp_card)
        stats_layout.addWidget(self.level_card)
        stats_layout.addWidget(self.streak_card)
        container_layout.addLayout(stats_layout)

        # ========== DAILY CHALLENGE ==========
        challenge_group = QGroupBox("🏆 Daily Challenge")
        challenge_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #e0e0e0;
                border-radius: 12px;
                background-color: white;
            }
        """)
        
        challenge_layout = QVBoxLayout()
        challenge_layout.setSpacing(10)
        
        self.challenge_label = QLabel('🎯 Complete 3 questions today to earn 50 XP!')
        self.challenge_label.setWordWrap(True)
        self.challenge_label.setStyleSheet("font-size: 13px; padding: 5px;")
        challenge_layout.addWidget(self.challenge_label)

        self.challenge_btn = QPushButton('Start Challenge (+50 XP)')
        self.challenge_btn.setMinimumHeight(40)
        self.challenge_btn.setStyleSheet("""
            QPushButton {
                background-color: #FF9800;
                color: white;
                border: none;
                border-radius: 8px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #F57C00;
            }
        """)
        challenge_layout.addWidget(self.challenge_btn)
        
        challenge_group.setLayout(challenge_layout)
        container_layout.addWidget(challenge_group)

        # ========== QUICK ACCESS ==========
        nav_group = QGroupBox("Quick Access")
        nav_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #e0e0e0;
                border-radius: 12px;
                background-color: white;
            }
        """)
        
        nav_grid = QGridLayout()
        nav_grid.setSpacing(12)
        
        buttons = [
            ('🤖 AI Tutor Chat', '#2196F3', 0, 0),
            ('📝 Generate Notes', '#4CAF50', 0, 1),
            ('📚 Exam Prep Mode', '#FF9800', 1, 0),
            ('🃏 Flashcards', '#9C27B0', 1, 1),
        ]

        for label, color, row, col in buttons:
            btn = QPushButton(label)
            btn.setMinimumHeight(60)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {color};
                    color: white;
                    border: none;
                    border-radius: 10px;
                    font-size: 13px;
                    font-weight: bold;
                }}
                QPushButton:hover {{
                    opacity: 0.9;
                }}
            """)
            nav_grid.addWidget(btn, row, col)

        nav_group.setLayout(nav_grid)
        container_layout.addWidget(nav_group)
        
        # Add stretch
        container_layout.addStretch()
        
        # Set container as scroll area widget
        scroll_area.setWidget(container)
        
        # Add scroll area to main layout
        main_layout.addWidget(scroll_area)

    def _load_available_grades(self):
        """Load available grades from knowledge_base directory"""
        try:
            possible_paths = ["knowledge_base", "../knowledge_base", "./knowledge_base"]
            kb_path = None
            for path in possible_paths:
                if os.path.exists(path):
                    kb_path = path
                    break
            
            if kb_path:
                grades = [d for d in os.listdir(kb_path) 
                         if os.path.isdir(os.path.join(kb_path, d)) 
                         and d.startswith("class-")]
                grades.sort(key=lambda x: int(x.split("-")[1]) if x.split("-")[1].isdigit() else 999)
                
                if grades:
                    self.grade_combo.addItems(grades)
                    self.grade_combo.setCurrentIndex(0)
                    self.selection_status.setText("✅ Select a subject to start")
                    self.selection_status.setStyleSheet("""
                        color: #2E7D32; 
                        font-size: 12px; 
                        padding: 8px; 
                        background-color: #E8F5E9; 
                        border-radius: 6px;
                    """)
                else:
                    self.selection_status.setText("⚠️ No grade folders found")
            else:
                self.selection_status.setText("⚠️ knowledge_base folder not found!")
        except Exception as e:
            self.selection_status.setText(f"⚠️ Error: {str(e)}")

    def _load_subjects_for_grade(self, grade: str):
        """Load subjects for selected grade"""
        self.subject_combo.clear()
        if not grade:
            return
            
        try:
            possible_paths = ["knowledge_base", "../knowledge_base", "./knowledge_base"]
            kb_path = None
            for path in possible_paths:
                if os.path.exists(path):
                    kb_path = path
                    break
            
            if kb_path:
                grade_path = os.path.join(kb_path, grade)
                if os.path.exists(grade_path):
                    subjects = [d for d in os.listdir(grade_path) 
                               if os.path.isdir(os.path.join(grade_path, d))]
                    subjects.sort()
                    self.subject_combo.addItems(subjects)
                    
                    if subjects:
                        self.subject_combo.setCurrentIndex(0)
                        self.selection_status.setText(f"✅ Ready: {grade} - {subjects[0]}")
                        self.selection_status.setStyleSheet("""
                            color: #2E7D32; 
                            font-size: 12px; 
                            padding: 8px; 
                            background-color: #E8F5E9; 
                            border-radius: 6px;
                        """)
                        self.chat_display.append(f"\n📚 <b>Selected: {grade} - {subjects[0]}</b>")
                        self.chat_display.append("💡 You can now ask questions!\n")
        except Exception as e:
            self.selection_status.setText(f"⚠️ Error: {str(e)}")

    def on_grade_changed(self, grade: str):
        if grade:
            self._load_subjects_for_grade(grade)

    def send_question(self):
        grade = self.grade_combo.currentText()
        subject = self.subject_combo.currentText()
        
        if not grade or not subject:
            QMessageBox.warning(self, "Selection Required", "Please select both a grade and a subject.")
            return
        
        question = self.question_input.toPlainText().strip()
        if not question:
            QMessageBox.warning(self, "Empty Question", "Please enter a question.")
            return
        
        self.send_btn.setEnabled(False)
        self.send_btn.setText("⏳ Processing... (5-6 min)")
        
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFormat("AI is thinking... Please wait (5-6 minutes)")
        
        self.chat_display.append(f"\n👤 <b>You ({grade} - {subject}):</b>")
        self.chat_display.append(f"{question}")
        self.question_input.clear()
        
        self.chat_display.append("🤔 <b>AI is processing...</b>")
        self.chat_display.append("   ⏱️ <i>First response takes 5-6 minutes. Please wait...</i>")
        self.chat_display.append("   <i>Response will appear here when ready...</i>\n")
        self.chat_display.ensureCursorVisible()
        
        self.chat_worker = ChatWorker(question, grade, subject, self.student_id)
        self.chat_worker.response_received.connect(self.on_chat_response)
        self.chat_worker.error_occurred.connect(self.on_chat_error)
        self.chat_worker.start()

    def on_chat_response(self, answer: str):
        """Handle successful chat response"""
        self.progress_bar.setVisible(False)
        
        # Clear the processing messages by resetting display
        current_text = self.chat_display.toPlainText()
        lines = current_text.split('\n')
        
        # Find and remove the processing lines
        new_lines = []
        skip_mode = False
        for line in lines:
            if 'AI is processing' in line or 'first response takes' in line or 'Please wait' in line or 'Response will appear' in line:
                skip_mode = True
                continue
            if skip_mode and line.strip() == '':
                skip_mode = False
                continue
            if not skip_mode:
                new_lines.append(line)
        
        # Remove empty lines at the end
        while new_lines and new_lines[-1].strip() == '':
            new_lines.pop()
        
        # Clear and rebuild
        self.chat_display.clear()
        self.chat_display.append('\n'.join(new_lines))
        
        # Add answer
        self.chat_display.append(f"🤖 <b>AI Tutor:</b>")
        self.chat_display.append(f"{answer}\n")
        self.chat_display.append("─" * 60)
        self.chat_display.ensureCursorVisible()
        
        self.send_btn.setEnabled(True)
        self.send_btn.setText("📤 Send Message")

    def on_chat_error(self, error_msg: str):
        """Handle chat error"""
        self.progress_bar.setVisible(False)
        
        # Clear processing messages
        current_text = self.chat_display.toPlainText()
        lines = current_text.split('\n')
        
        new_lines = []
        skip_mode = False
        for line in lines:
            if 'AI is processing' in line or 'first response takes' in line or 'Please wait' in line or 'Response will appear' in line:
                skip_mode = True
                continue
            if skip_mode and line.strip() == '':
                skip_mode = False
                continue
            if not skip_mode:
                new_lines.append(line)
        
        while new_lines and new_lines[-1].strip() == '':
            new_lines.pop()
        
        self.chat_display.clear()
        self.chat_display.append('\n'.join(new_lines))
        
        self.chat_display.append(f"❌ <b>Error:</b> {error_msg}\n")
        self.chat_display.append("─" * 60)
        
        self.send_btn.setEnabled(True)
        self.send_btn.setText("📤 Send Message")

    def clear_chat(self):
        self.chat_display.clear()
        self.chat_display.append("👋 <b>Welcome to VIDYA AI Tutor!</b>")
        self.chat_display.append("Select a grade and subject above, then ask me any question.")
        self.chat_display.append("")
        self.chat_display.append("⏱️ <b>IMPORTANT:</b> First response takes 5-6 minutes.\n")
        
        grade = self.grade_combo.currentText()
        subject = self.subject_combo.currentText()
        if grade and subject:
            self.chat_display.append(f"📚 <b>Current: {grade} - {subject}</b>\n")

    def _update_datetime(self):
        now = datetime.datetime.now()
        self.date_label.setText(now.strftime('%A, %d %B %Y | %I:%M %p'))

    def load_student_data(self, student_id: int):
        self.student_id = student_id
        try:
            with httpx.Client(timeout=5) as client:
                r = client.get(f'{API_BASE}/student/{student_id}')
                if r.status_code == 200:
                    data = r.json()
                    self.student_name = data.get('name', 'Student')
                    self.welcome_label.setText(f'Welcome back, {self.student_name}!')
                    self.xp_card.update_value(str(data.get('xp_points', 0)))
                    self.level_card.update_value(str(data.get('level', 1)))
                    self.streak_card.update_value(f"{data.get('study_streak', 0)} days")
        except Exception as e:
            self.welcome_label.setText('Welcome to VIDYA AI!')