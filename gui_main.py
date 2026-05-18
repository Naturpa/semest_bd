import sys
import oracledb as cx_Oracle
from PyQt5.QtWidgets import (QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout,
                             QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QLineEdit, QDateEdit, QComboBox, QCheckBox, QMessageBox,
                             QFormLayout, QDialog, QDialogButtonBox, QHeaderView, QGroupBox)
from PyQt5.QtCore import Qt, QDate, pyqtSignal
from PyQt5.QtGui import QFont, QColor


# ============================================================
# 1. МОДУЛЬ РАБОТЫ С БАЗОЙ ДАННЫХ
# ============================================================
class Database:
    def __init__(self, dsn: str, username: str, password: str):
        self.dsn = dsn
        self.username = username
        self.password = password
        self.conn = None

    def connect(self):
        try:
            # Используем именованные параметры для совместимости с oracledb
            self.conn = cx_Oracle.connect(user=self.username, password=self.password, dsn=self.dsn)
            return True
        except cx_Oracle.Error as e:
            QMessageBox.critical(None, "Ошибка подключения", f"Не удалось подключиться к БД:\n{e}")
            return False

    def execute_query(self, query, params=None):
        if not self.conn: self.connect()
        cursor = self.conn.cursor()
        cursor.execute(query, params)
        results = cursor.fetchall()
        cursor.close()
        return results

    def call_procedure(self, proc_name, *params):
        if not self.conn:
            if not self.connect():
                return False  # Если подключение не удалось, прерываем выполнение

        cursor = self.conn.cursor()
        try:
            print(f"🔄 Вызов процедуры: {proc_name} с параметрами {params}")
            cursor.callproc(proc_name, params)
            self.conn.commit()
            print("✅ Транзакция зафиксирована")
            return True
        except Exception as e:  # oracledb использует DatabaseError, но Exception надёжнее для перехвата всех сетевых/SQL-ошибок
            self.conn.rollback()
            error_msg = f"❌ Ошибка в процедуре {proc_name}: {e}"
            print(error_msg)
            raise e  # Пробрасываем ошибку дальше, чтобы GUI мог показать QMessageBox
        finally:
            cursor.close()

    def call_proc_refcursor(self, proc_name, params):
        """Вызов процедуры с OUT параметром SYS_REFCURSOR"""
        if not self.conn: self.connect()
        cursor = self.conn.cursor()
        out_cursor = cursor.var(cx_Oracle.CURSOR)
        cursor.callproc(proc_name, params + (out_cursor,))
        ref_cursor = out_cursor.getvalue()
        results = ref_cursor.fetchall()
        ref_cursor.close()
        cursor.close()
        return results


# ============================================================
# 2. УНИВЕРСАЛЬНАЯ ВКЛАДКА CRUD
# ============================================================
class CRUDTab(QWidget):
    def __init__(self, db: Database, entity_name: str, fetch_query: str, columns: list,
                 insert_proc: str, update_proc: str, delete_proc: str, field_names: list):
        super().__init__()
        self.db = db
        self.entity = entity_name
        self.fetch_query = fetch_query
        self.columns = columns
        self.insert_proc = insert_proc
        self.update_proc = update_proc
        self.delete_proc = delete_proc
        self.fields = field_names
        self.current_row = None

        self.init_ui()
        self.refresh_data()

    def init_ui(self):
        layout = QVBoxLayout()

        # Таблица
        self.table = QTableWidget()
        self.table.setColumnCount(len(self.columns))
        self.table.setHorizontalHeaderLabels(self.columns)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.itemSelectionChanged.connect(self.on_row_selected)
        layout.addWidget(self.table)

        # Форма ввода
        form_group = QGroupBox(f"Данные: {self.entity}")
        form_layout = QFormLayout()
        self.inputs = {}
        for f in self.fields:
            le = QLineEdit()
            self.inputs[f] = le
            form_layout.addRow(f.replace('_', ' ').title(), le)
        form_group.setLayout(form_layout)
        layout.addWidget(form_group)

        # Кнопки
        btn_layout = QHBoxLayout()
        self.btn_add = QPushButton("➕ Добавить")
        self.btn_upd = QPushButton("✏️ Изменить")
        self.btn_del = QPushButton("🗑 Удалить")
        self.btn_ref = QPushButton("🔄 Обновить")
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_upd)
        btn_layout.addWidget(self.btn_del)
        btn_layout.addWidget(self.btn_ref)
        layout.addLayout(btn_layout)

        self.btn_add.clicked.connect(self.add_record)
        self.btn_upd.clicked.connect(self.update_record)
        self.btn_del.clicked.connect(self.delete_record)
        self.btn_ref.clicked.connect(self.refresh_data)
        self.setLayout(layout)

    def refresh_data(self):
        self.table.setRowCount(0)
        try:
            data = self.db.execute_query(self.fetch_query)
            for row in data:
                self.table.insertRow(0)
                for i, val in enumerate(row):
                    item = QTableWidgetItem(str(val) if val is not None else "")
                    self.table.setItem(0, i, item)
        except Exception as e:
            QMessageBox.warning(self, "Ошибка", f"Не удалось загрузить данные:\n{e}")

    def on_row_selected(self):
        selected = self.table.selectedItems()
        if not selected: return
        self.current_row = selected[0].row()
        for i, f in enumerate(self.fields):
            val = self.table.item(self.current_row, i).text()
            self.inputs[f].setText(val if val else "")

    def get_values(self):
        return [self.inputs[f].text() or None for f in self.fields]

    def add_record(self):
        try:
            # Формируем параметры БЕЗ ID (он генерируется автоматически)
            if self.entity == "VEHICLE":
                # ins_vehicle(p_category, p_brand, p_model, p_reg, p_year, p_cap)
                self.db.call_procedure(self.insert_proc,
                                       self.inputs["p_category"].text(),
                                       self.inputs["p_brand"].text(),
                                       self.inputs["p_model"].text(),
                                       self.inputs["p_reg"].text(),
                                       int(self.inputs["p_year"].text() or 0),
                                       float(self.inputs["p_cap"].text() or 0) if self.inputs["p_cap"].text() else None
                                       )
            elif self.entity == "DRIVER":
                # ins_driver(p_fname, p_lname, p_license, p_license_cat)
                self.db.call_procedure(self.insert_proc,
                                       self.inputs["p_fname"].text(),
                                       self.inputs["p_lname"].text(),
                                       self.inputs["p_license"].text(),
                                       self.inputs["p_license_cat"].text()
                                       )
            elif self.entity == "НАЗНАЧЕНИЯ":
                # ins_assignment(p_vehicle_id, p_driver_id)
                self.db.call_procedure(self.insert_proc,
                                       int(self.inputs["p_vehicle_id"].text()),
                                       int(self.inputs["p_driver_id"].text())
                                       )

            QMessageBox.information(self, "Успех", f"Запись в {self.entity} добавлена")
            self.refresh_data()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))

    def update_record(self):
        if self.current_row is None:
            return QMessageBox.warning(self, "Внимание", "Выберите строку для изменения")

        try:
            print(f"\n=== ОБНОВЛЕНИЕ ЗАПИСИ ===")
            row_id = self.table.item(self.current_row, 0).text()
            print(f"Entity: {self.entity}, ID: {row_id}")

            if self.entity == "VEHICLE":
                # Получаем значения из полей ввода
                status_val = self.inputs.get("p_status")
                write_off_val = self.inputs.get("p_write_off")

                status = status_val.text().strip() if status_val and status_val.text() else None
                write_off = write_off_val.text().strip() if write_off_val and write_off_val.text() else None

                print(f"Параметры: id={row_id}, status={status}, write_off={write_off}")

                # Вызываем процедуру
                self.db.call_procedure(self.update_proc, row_id, status, write_off)

            elif self.entity == "DRIVER":
                status_val = self.inputs.get("p_status")
                status = status_val.text().strip() if status_val and status_val.text() else None

                print(f"Параметры: id={row_id}, status={status}")
                self.db.call_procedure(self.update_proc, row_id, status)

            elif self.entity == "НАЗНАЧЕНИЯ":
                end_date_val = self.inputs.get("p_end_date")
                end_date = end_date_val.text().strip() if end_date_val and end_date_val.text() else None

                print(f"Параметры: id={row_id}, end_date={end_date}")
                self.db.call_procedure(self.update_proc, row_id, end_date)
            else:
                raise Exception(f"Неизвестная сущность: {self.entity}")

            QMessageBox.information(self, "Успех", "Запись успешно изменена!")
            self.refresh_data()

        except Exception as e:
            QMessageBox.critical(self, "Ошибка обновления",
                                 f"Не удалось изменить запись:\n{str(e)}")
            print(f"❌ Ошибка update: {e}")
            import traceback
            traceback.print_exc()

    def delete_record(self):
        if self.current_row is None:
            return QMessageBox.warning(self, "Внимание", "Выберите строку для удаления")
        row_id = self.table.item(self.current_row, 0).text()
        try:
            self.db.call_procedure(self.delete_proc, row_id)
            QMessageBox.information(self, "Успех", "Запись удалена")
            self.refresh_data()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))


# ============================================================
# 3. ВКЛАДКА ЛОГИРОВАНИЯ И ОТЧЕТОВ
# ============================================================
class LogTab(QWidget):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.init_ui()
        self.refresh_log()

    def init_ui(self):
        layout = QVBoxLayout()

        # Фильтры
        filter_layout = QHBoxLayout()
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_to = QDateEdit(QDate.currentDate())
        self.action_type = QComboBox()
        self.action_type.addItems(["Все", "INSERT", "UPDATE", "DELETE"])

        filter_layout.addWidget(QLabel("С:"))
        filter_layout.addWidget(self.date_from)
        filter_layout.addWidget(QLabel("По:"))
        filter_layout.addWidget(self.date_to)
        filter_layout.addWidget(QLabel("Тип:"))
        filter_layout.addWidget(self.action_type)
        layout.addLayout(filter_layout)

        btn_log = QPushButton("📋 Загрузить лог")
        btn_log.clicked.connect(self.refresh_log)
        layout.addWidget(btn_log)

        # Таблица логов
        self.log_table = QTableWidget()
        self.log_table.setColumnCount(5)
        self.log_table.setHorizontalHeaderLabels(["Log ID", "Сущность", "Тип", "Дата", "Старые данные (JSON)"])
        self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.log_table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.log_table)

        # Кнопки действий
        action_layout = QHBoxLayout()
        self.btn_undo = QPushButton("↩️ Отменить выбранное")
        self.btn_undo.clicked.connect(self.undo_operation)
        self.btn_report = QPushButton("📊 Сводный отчет")
        self.btn_report.clicked.connect(self.show_report)
        action_layout.addWidget(self.btn_undo)
        action_layout.addWidget(self.btn_report)
        layout.addLayout(action_layout)

        self.setLayout(layout)

    def refresh_log(self):
        print("\n=== ЗАГРУЗКА ЛОГОВ ===")
        self.log_table.setRowCount(0)

        try:
            d1 = self.date_from.date().toPyDate()
            d2 = self.date_to.date().toPyDate()
            act = self.action_type.currentText() if self.action_type.currentText() != "Все" else None

            print(f"Фильтр: {d1} - {d2}, тип: {act}")

            data = self.db.call_proc_refcursor('PKG_LOG_MGMT.view_log', (d1, d2, act))
            print(f"✅ Получено {len(data)} записей")

            if len(data) > 0:
                print(f"Пример первой записи: {data[0]}")
                print(f"Количество колонок в таблице: {self.log_table.columnCount()}")
                print(
                    f"Заголовки колонок: {[self.log_table.horizontalHeaderItem(i).text() for i in range(self.log_table.columnCount())]}")

            for row_idx, row in enumerate(data):
                self.log_table.insertRow(row_idx)
                for i, val in enumerate(row):
                    if hasattr(val, 'read'):
                        try:
                            val_str = val.read()
                        except:
                            val_str = ""
                    elif val is None:
                        val_str = ""
                    else:
                        val_str = str(val)

                    item = QTableWidgetItem(val_str)
                    self.log_table.setItem(row_idx, i, item)

                    # Для первой строки выводим отладку
                    if row_idx == 0:
                        print(f"Колонка {i}: {val_str[:50]}...")

        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить логи:\n{str(e)}")
            print(f"❌ Ошибка: {e}")
            import traceback
            traceback.print_exc()

    def undo_operation(self):
        selected = self.log_table.selectedItems()
        if not selected:
            return QMessageBox.warning(self, "Внимание", "Выберите операцию для отмены")

        try:
            # Получаем номер строки из первого выбранного элемента
            row = selected[0].row()

            # Явно берем значение из ПЕРВОЙ колонки (Log ID)
            log_id_item = self.log_table.item(row, 0)

            if log_id_item is None:
                QMessageBox.critical(self, "Ошибка",
                                     "Не удалось получить Log ID из таблицы.\n"
                                     "Убедитесь что таблица содержит данные.")
                return

            log_id_text = log_id_item.text().strip()
            print(f"\n=== ОТМЕНА ОПЕРАЦИИ ===")
            print(f"Row: {row}")
            print(f"Log ID (из колонки 0): {log_id_text}")
            print(f"Всего выделено ячеек: {len(selected)}")

            # Проверяем что это число
            try:
                log_id = int(log_id_text)
            except ValueError:
                # Если не число, ищем числовое значение в строке
                found = False
                for col in range(self.log_table.columnCount()):
                    item = self.log_table.item(row, col)
                    if item:
                        try:
                            log_id = int(item.text().strip())
                            print(f"✅ Найдено число в колонке {col}: {log_id}")
                            found = True
                            break
                        except:
                            continue

                if not found:
                    QMessageBox.critical(self, "Ошибка",
                                         f"Не удалось найти Log ID в строке {row}.\n"
                                         f"Содержимое строки:\n{[self.log_table.item(row, i).text() if self.log_table.item(row, i) else '' for i in range(self.log_table.columnCount())]}")
                    return

            print(f"Log ID для отмены: {log_id}")

            reply = QMessageBox.question(self, 'Подтверждение',
                                         f'Вы действительно хотите отменить операцию #{log_id}?',
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)

            if reply == QMessageBox.Yes:
                print(f"Вызов PKG_LOG_MGMT.undo_log({log_id})")
                self.db.call_procedure('PKG_LOG_MGMT.undo_log', log_id)
                QMessageBox.information(self, "Успех", f"Операция {log_id} успешно отменена!")
                self.refresh_log()

                # Обновляем текущую вкладку
                main_window = self.window()
                if hasattr(main_window, 'currentWidget'):
                    current_tab = main_window.currentWidget()
                    if hasattr(current_tab, 'refresh_data'):
                        current_tab.refresh_data()

        except Exception as e:
            QMessageBox.critical(self, "Ошибка отката", f"Не удалось отменить операцию:\n{str(e)}")
            print(f"❌ Ошибка: {e}")
            import traceback
            traceback.print_exc()

    def show_report(self):
        print("\n=== ФОРМИРОВАНИЕ ОТЧЕТА ===")

        # Создаем диалог с таймаутом
        dlg = QDialog(self)
        dlg.setWindowTitle("Настройки отчета")
        dlg.setModal(True)

        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Выберите приоритет сортировки:"))

        f1 = QCheckBox("1. По названию сущности")
        f2 = QCheckBox("2. По типу операции")
        f3 = QCheckBox("3. По количеству")

        lay.addWidget(f1)
        lay.addWidget(f2)
        lay.addWidget(f3)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        lay.addWidget(btns)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)

        # Показываем диалог
        result = dlg.exec_()

        if result != QDialog.Accepted:
            print("Отмена отчета")
            return

        try:
            # Передаем 1 или 0 вместо True/False!
            params = (
                1 if f1.isChecked() else 0,
                1 if f2.isChecked() else 0,
                1 if f3.isChecked() else 0
            )
            print(f"Флаги сортировки: flag1={params[0]}, flag2={params[1]}, flag3={params[2]}")

            # Вызываем с таймаутом
            from PyQt5.QtCore import QTimer

            # Показываем индикатор загрузки
            progress_msg = QMessageBox(self)
            progress_msg.setWindowTitle("Формирование отчета")
            progress_msg.setText("Пожалуйста, подождите...")
            progress_msg.setStandardButtons(QMessageBox.NoButton)

            # Запускаем в отдельном потоке (упрощенно - просто вызываем)
            data = self.db.call_proc_refcursor('PKG_LOG_MGMT.log_summary', params)
            print(f"✅ Отчет сформирован: {len(data)} строк")

            self.show_report_window(data)

        except Exception as e:
            error_msg = f"Ошибка формирования отчета:\n{str(e)}"
            QMessageBox.critical(self, "Ошибка отчета", error_msg)
            print(f"❌ Ошибка отчета: {e}")
            import traceback
            traceback.print_exc()

    def show_report_window(self, data):
        dlg = QDialog(self)
        dlg.setWindowTitle("Сводный отчет")
        dlg.resize(400, 300)
        lay = QVBoxLayout(dlg)
        table = QTableWidget()
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["Сущность", "Тип операции", "Количество"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for row in data:
            table.insertRow(0)
            for i, val in enumerate(row):
                table.setItem(0, i, QTableWidgetItem(str(val)))
        lay.addWidget(table)
        dlg.setLayout(lay)
        dlg.exec_()


# ============================================================
# 4. ГЛАВНОЕ ОКНО
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ИС Автопредприятия | Семестровая работа (Часть 2)")
        self.resize(1100, 700)

        # 🔧 НАСТРОЙКИ ПОДКЛЮЧЕНИЯ (измените под вашу БД)
        self.db = Database(
            dsn="//localhost:1521/XE",
            username="system",
            password="turuk2021nas"
        )

        if not self.db.connect():
            sys.exit(1)

        self.init_ui()

    def init_ui(self):
        tabs = QTabWidget()

        # Вкладка 1: VEHICLE
        # Вкладка 1: VEHICLE
        tabs.addTab(CRUDTab(self.db, "VEHICLE",
                            # 1. Добавляем status и write_off_date в SELECT
                            "SELECT vehicle_id, category, brand, model, reg_number, year_made, capacity, status, write_off_date FROM vehicle",

                            # 2. Добавляем заголовки для новых столбцов
                            ["ID", "Категория", "Марка", "Модель", "Гос.номер", "Год", "Вместимость", "Статус",
                             "Дата списания"],

                            "PKG_BUSINESS_OPS.ins_vehicle",
                            "PKG_BUSINESS_OPS.upd_vehicle",
                            "PKG_BUSINESS_OPS.del_vehicle",

                            # 3. Добавляем имена полей ввода (p_status, p_write_off)
                            ["p_id", "p_category", "p_brand", "p_model", "p_reg", "p_year", "p_cap", "p_status",
                             "p_write_off"]),
                    "🚗 Транспорт")
        # Вкладка 2: DRIVER
        tabs.addTab(CRUDTab(self.db, "DRIVER",
                            "SELECT driver_id, first_name, last_name, license_number, license_category FROM driver",
                            ["ID", "Имя", "Фамилия", "Номер прав", "Категория"],
                            "PKG_BUSINESS_OPS.ins_driver",
                            "PKG_BUSINESS_OPS.upd_driver",
                            "PKG_BUSINESS_OPS.del_driver",
                            ["p_id", "p_fname", "p_lname", "p_license", "p_license_cat"]), "👨‍✈️ Водители")

        # Вкладка 3: VEHICLE_DRIVER
        tabs.addTab(CRUDTab(self.db, "НАЗНАЧЕНИЯ",
                            "SELECT assignment_id, vehicle_id, driver_id, assignment_date FROM vehicle_driver",
                            ["ID", "ID Авто", "ID Водителя", "Дата назначения"],
                            "PKG_BUSINESS_OPS.ins_assignment",
                            "PKG_BUSINESS_OPS.upd_assignment",
                            "PKG_BUSINESS_OPS.del_assignment",
                            ["p_id", "p_vehicle_id", "p_driver_id", "p_end_date"]), "🔗 Закрепления")

        # Вкладка 4: ЛОГИ И ОТЧЕТЫ
        tabs.addTab(LogTab(self.db), "📜 Лог / Отчеты")

        self.setCentralWidget(tabs)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())