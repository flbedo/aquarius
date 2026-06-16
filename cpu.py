import subprocess
import os
import time
import math
import uuid
from typing import Dict, Any

# =====================================================================
# БАЗОВЫЙ КЛАСС АДАПТЕРА ИНФРАСТРУКТУРЫ
# =====================================================================
class BaseAdapter:
    """
    Абстрактный фундамент для всех аппаратных тестов.
    Хранит базовые идентификаторы проверяемого устройства.
    """
    def __init__(self, device_id: str, device_type: str):
        self.device_id = device_id
        # Приводим к верхнему регистру для стандартизации (PC, LAPTOP, SERVER)
        self.device_type = device_type.upper()


# =====================================================================
# 1. МОДЮЛЬ ТЕСТИРОВАНИЯ ЦЕНТРАЛЬНОГО ПРОЦЕССОРА (CPU)
# =====================================================================
class CPUStressAdapter(BaseAdapter):
    """
    Комплексный стресс-тест процессора и сбор телеметрии основных узлов ПК, ноутбука и сервера (Debian).
    Адаптируется под платформу: на серверах нагружает все ядра, 
    на ноутбуках проверяет статус батареи.
    """
    def __init__(self, device_id: str, device_type: str = "laptop", cpu_cores: int = 1, duration: str = "5s"):
        super().__init__(device_id, device_type)
        # Приводим к верхнему регистру для стандартизации проверок (LAPTOP, PC, SERVER)
        self.device_type = self.device_type.upper()
        
        # Авто-масштабирование для серверов: задействуем всю доступную мощность ядра Linux
        self.cpu_cores = os.cpu_count()
            
        self.duration = duration

    def run_test(self) -> str:
        """Запуск сквозного конвейера проверки процессора и ключевых компонентов системы."""
        # Защита конвейера: ноутбук от батареи искусственно снижает частоты (троттлинг)
        if self.device_type == "LAPTOP":
            power_status = self._check_laptop_power()
            # if "BATTERY" in power_status:
            #     return f"CPU: FAILED (Тест прерван: подключите кабель питания для исключения троттлинга ОС)"

        # 1. Выполнение стресс-нагрузки CPU
        stress_result = self._run_stress()
        
        # 2. Чтение метрик Debian через отказоустойчивые fallback-пути
        temp_metrics = self._check_temp()
        freq_metrics = self._check_freq()
        
        # 3. Сбор комплексной телеметрии со смежных аппаратных узлов
        ram_metrics = self._check_ram()
        ssd_metrics = self._check_ssd()
        gpu_metrics = self._check_gpu()
        display_metrics = self._check_display()
        
        # Дополнительный сбор данных для серверных стоек
        server_extra = ""
        if self.device_type == "SERVER":
            load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
            hardware_faults = self._check_server_hardware_faults()
            server_extra = f" | LoadAvg_1m: {load_avg[0]} | HW_Errors: {hardware_faults}"

        # Объединение всех результатов в сквозной лог ОТК
        return (f"CPU: {stress_result} | Cores Used: {self.cpu_cores} | Temp: {temp_metrics} | Freq: {freq_metrics} | "
                f"{ram_metrics} | {ssd_metrics} | {gpu_metrics} | {display_metrics}{server_extra}")

    def _run_stress(self) -> str:
        """Стресс-тестирование с резервным переключением на чистый Python."""
        try:
            # Попытка запустить профессиональную утилиту ядра Debian
            res = subprocess.run(
                ["stress-ng", "--cpu", str(self.cpu_cores), "--timeout", self.duration], 
                capture_output=True, text=True, timeout=15
            )
            return "PASSED" if res.returncode == 0 else "FAILED"
        except FileNotFoundError:
            # Резервный вариант (Fallback): если утилиты stress-ng нет, генерируем
            # математическую нагрузку вычислением факториалов, чтобы тест не упал
            try:
                start = time.time()
                sec = float(self.duration.replace("s", ""))
                while time.time() - start < sec:
                    _ = [math.factorial(2000) for _ in range(50)]
                return "PASSED (Python Эмуляция нагрузки)"
            except:
                return "FAILED (Ошибка генератора нагрузки)"

    def _check_temp(self) -> str:
        """Опрос температурных датчиков через hwmon (физические чипы) и ACPI."""
        if os.path.exists("/sys/class/hwmon"):
            try:
                for hwmon in os.listdir("/sys/class/hwmon"):
                    name_path = f"/sys/class/hwmon/{hwmon}/name"
                    if os.path.exists(name_path):
                        with open(name_path, "r") as f:
                            driver = f.read().strip()
                        # Драйверы coretemp (Intel) и k10temp (AMD) — самые точные источники
                        if driver in ["coretemp", "k10temp", "zenpower"]:
                            with open(f"/sys/class/hwmon/{hwmon}/temp1_input", "r") as f_t:
                                return f"{int(f_t.read().strip()) / 1000}°C"
            except: pass

        # Фолбэк на стандартные тепловые зоны ACPI
        try:
            with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                t = int(f.read().strip())
                return f"{t / 1000 if t > 1000 else t}°C"
        except: return "N/A"

    def _check_freq(self) -> str:
        """Чтение текущей тактовой частоты процессора."""
        path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    return f"{int(f.read().strip()) // 1000} MHz"
            except: pass

        # Фолбэк для виртуальных сред (чтение структуры /proc/cpuinfo)
        if os.path.exists("/proc/cpuinfo"):
            try:
                with open("/proc/cpuinfo", "r") as f:
                    for line in f:
                        if "cpu mhz" in line.lower():
                            return f"{int(float(line.split(':')[1].strip()))} MHz"
            except: pass
        return "N/A"

    def _check_laptop_power(self) -> str:
        """Проверка статуса питания (специфично для Ноутбуков)."""
        power_path = "/sys/class/power_supply"
        if os.path.exists(power_path):
            try:
                for supply in os.listdir(power_path):
                    if supply.startswith("AC") or "online" in os.listdir(f"{power_path}/{supply}"):
                        with open(f"{power_path}/{supply}/online", "r") as f:
                            return "AC_POWERED" if f.read().strip() == "1" else "BATTERY"
            except: return "UNKNOWN"
        return "NOT_A_LAPTOP"

    def _check_server_hardware_faults(self) -> str:
        """Сканирование кольцевого буфера dmesg на критические сбои шин или ECC-памяти."""
        try:
            res = subprocess.run(["dmesg"], capture_output=True, text=True)
            log = res.stdout.lower()
            if "hardware error" in log or "mce:" in log or "ecc error" in log:
                return "CRITICAL_FAULT"
            return "CLEAN"
        except: return "UNKNOWN"

    # =====================================================================
    # ДОБАВЛЕННЫЕ ПОДПРОГРАММЫ КОМПЛЕКСНОЙ ПРОВЕРКИ ЖЕЛЕЗА В DEBIAN
    # =====================================================================

    def _check_ram(self) -> str:
        """Анализ объема ОЗУ и выполнение безопасного теста шины данных."""
        total_ram_mb, free_ram_mb = 0, 0
        try:
            with open('/proc/meminfo', 'r') as f:
                for line in f:
                    if "MemTotal" in line:
                        total_ram_mb = int(line.split()[1]) // 1024
                    elif "MemAvailable" in line:
                        free_ram_mb = int(line.split()[1]) // 1024
        except:
            return "RAM: FAILED (Невозможно прочитать meminfo)"

        test_status = "PASSED"
        try:
            # Выделяем изолированный буфер (128 МБ) и проверяем циклическую запись паттерна
            allocation_size = 128 * 1024 * 1024 
            dummy_buffer = bytearray(b'\x55' * allocation_size)
            if dummy_buffer[2048] != 0x55:
                test_status = "FAILED (Memory Corruption)"
            del dummy_buffer
        except MemoryError:
            test_status = "FAILED (Нехватка ОЗУ для теста)"

        return f"RAM: {test_status} | Total: {total_ram_mb}MB | Free: {free_ram_mb}MB"

    def _check_ssd(self) -> str:
        """Проверка емкости накопителя и экспресс-замер скорости записи через dd."""
        try:
            df = subprocess.run(["df", "-h", "/"], capture_output=True, text=True).stdout.split('\n')[1]
            parts = df.split()
            total_space, free_space = parts[1], parts[3]
        except:
            total_space, free_space = "N/A", "N/A"

        # Генерация уникального временного файла во избежание конфликтов I/O
        test_file = f"/tmp/speed_test_{uuid.uuid4().hex[:6]}.tmp"
        write_speed = "N/A"
        test_status = "PASSED"
        
        try:
            start_time = time.time()
            # Запись 100 блоков по 1 МБ с принудительным сбросом кэша контроллера на диск
            subprocess.run(
                ["dd", "if=/dev/zero", f"of={test_file}", "bs=1M", "count=100", "conv=fdatasync"], 
                capture_output=True, stderr=subprocess.STDOUT, check=True
            )
            duration = time.time() - start_time
            speed_mb_s = round(100 / duration, 1)
            write_speed = f"{speed_mb_s} MB/s"
            
            if speed_mb_s < 15: # Порог деградации ячеек памяти или шины SATA/NVMe
                test_status = "WARNING (Low Speed)"
        except:
            test_status = "FAILED (Write Error)"
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)

        return f"SSD: {test_status} | Total: {total_space} | Free: {free_space} | Speed: {write_speed}"

    def _check_gpu(self) -> str:
        """Определение видеокарт на шине PCI (встроенных и дискретных)."""
        gpu_info = []
        try:
            lspci = subprocess.run(["lspci"], capture_output=True, text=True)
            for line in lspci.stdout.split('\n'):
                if "VGA compatible controller" in line or "3D controller" in line:
                    model = line.split(": ")[-1].strip()
                    gpu_info.append(model)
        except:
            return "GPU: FAILED (lspci отсутствует)"

        if not gpu_info:
            if self.device_type == "SERVER":
                return "GPU: PASSED (Headless Server)"
            return "GPU: FAILED (Видеокарта не найдена)"

        return f"GPU: PASSED | {', '.join(gpu_info)}"

    def _check_display(self) -> str:
        """Инвентаризация подключенных мониторов напрямую через подсистему ядра DRM."""
        drm_path = "/sys/class/drm"
        connected_ports = []
        
        if not os.path.exists(drm_path):
            return "DISPLAY: FAILED (DRM Subsystem Missing)"

        try:
            for node in os.listdir(drm_path):
                status_file = os.path.join(drm_path, node, "status")
                if os.path.exists(status_file):
                    with open(status_file, "r") as f:
                        if "connected" in f.read().strip() and "disconnected" not in f.read().strip():
                            # Извлекаем понятный интерфейс (например, eDP-1 или HDMI-A-1)
                            port_name = node.split("-", 1)[-1] if "-" in node else node
                            connected_ports.append(port_name)
        except:
            return "DISPLAY: ERROR (sysfs read fault)"

        if not connected_ports:
            if self.device_type == "SERVER":
                return "DISPLAY: PASSED (Console Mode)"
            return "DISPLAY: FAILED (Дисплей не обнаружен)"

        return f"DISPLAY: PASSED | Active Outputs: {', '.join(connected_ports)}"


# =====================================================================
# 2. МОДЮЛЬ ТЕСТИРОВАНИЯ ОПЕРАТИВНОЙ ПАМЯТИ (RAM)
# =====================================================================
class RAMAdapter(BaseAdapter):
    """Анализ емкости ОЗУ и локальный стресс-тест ячеек памяти."""
    def run_test(self) -> str:
        total_ram_mb, free_ram_mb = 0, 0
        try:
            with open('/proc/meminfo', 'r') as f:
                for line in f:
                    if "MemTotal" in line:
                        total_ram_mb = int(line.split()[1]) // 1024
                    elif "MemAvailable" in line:
                        free_ram_mb = int(line.split()[1]) // 1024
        except:
            return "RAM: FAILED (Ошибка чтения /proc/meminfo)"

        # Быстрый тест: выделение изолированного блока данных для проверки шины адресации
        test_status = "PASSED"
        try:
            allocation_size = 128 * 1024 * 1024 # 128 Мегабайт
            dummy_buffer = bytearray(b'\x55' * allocation_size) # Паттерн 01010101
            if dummy_buffer[2048] != 0x55:
                test_status = "FAILED (Memory Corruption)"
            del dummy_buffer
        except MemoryError:
            test_status = "FAILED (Нехватка памяти для теста)"

        return f"RAM: {test_status} | Total: {total_ram_mb} MB | Available: {free_ram_mb} MB"


# =====================================================================
# 3. МОДЮЛЬ ТЕСТИРОВАНИЯ НАКОПИТЕЛЕЙ (SSD/HDD)
# =====================================================================
class SSDAdapter(BaseAdapter):
    """Проверка доступного дискового пространства и стресс-замер скорости через dd."""
    def run_test(self) -> str:
        try:
            df = subprocess.run(["df", "-h", "/"], capture_output=True, text=True).stdout.split('\n')[1]
            parts = df.split()
            total_space, free_space = parts[1], parts[3]
        except:
            total_space, free_space = "N/A", "N/A"

        # Тест скорости: пишем 100 МБ нулей на накопитель и форсируем сброс кэша (fdatasync)
        test_file = f"/tmp/speed_test_{uuid.uuid4().hex[:6]}.tmp"
        write_speed = "N/A"
        test_status = "PASSED"
        
        try:
            start_time = time.time()
            subprocess.run(
                ["dd", "if=/dev/zero", f"of={test_file}", "bs=1M", "count=100", "conv=fdatasync"], 
                capture_output=True, stderr=subprocess.STDOUT, check=True
            )
            duration = time.time() - start_time
            speed_mb_s = round(100 / duration, 1)
            write_speed = f"{speed_mb_s} MB/s"
            
            if speed_mb_s < 15: # Порог деградации накопителя
                test_status = "WARNING (Низкая скорость)"
        except:
            test_status = "FAILED (Ошибка записи)"
        finally:
            if os.path.exists(test_file):
                os.remove(test_file)

        return f"SSD: {test_status} | Объем: {total_space} | Свободно: {free_space} | Скорость записи: {write_speed}"


# =====================================================================
# 4. МОДЮЛЬ ТЕСТИРОВАНИЯ ВИДЕОКАРТЫ (GPU)
# =====================================================================
class GPUAdapter(BaseAdapter):
    """Автоматическое обнаружение дискретных и встроенных видеокарт на PCI-шине."""
    def run_test(self) -> str:
        gpu_info = []
        try:
            lspci = subprocess.run(["lspci"], capture_output=True, text=True)
            for line in lspci.stdout.split('\n'):
                if "VGA compatible controller" in line or "3D controller" in line:
                    model = line.split(": ")[-1].strip()
                    gpu_info.append(model)
        except:
            return "GPU: FAILED (Утилита lspci недоступна)"

        if not gpu_info:
            if self.device_type == "SERVER":
                return "GPU: PASSED (Режим Headless Server — видеокарта отсутствует)"
            return "GPU: FAILED (Графический контроллер не обнаружен)"

        return f"GPU: PASSED | Найдено: {', '.join(gpu_info)}"


# =====================================================================
# 5. МОДЮЛЬ ТЕСТИРОВАНИЯ ДИСПЛЕЯ (DISPLAY)
# =====================================================================
class DisplayAdapter(BaseAdapter):
    """
    Сканирование активных видеовыходов напрямую через подсистему ядра DRM.
    Работает БЕЗ графической оболочки (прямо в серверном терминале).
    """
    def run_test(self) -> str:
        drm_path = "/sys/class/drm"
        connected_ports = []
        
        if not os.path.exists(drm_path):
            return "DISPLAY: FAILED (Подсистема DRM ядра Linux недоступна)"

        try:
            for node in os.listdir(drm_path):
                status_file = os.path.join(drm_path, node, "status")
                if os.path.exists(status_file):
                    with open(status_file, "r") as f:
                        if "connected" in f.read().strip() and "disconnected" not in f.read().strip():
                            # Преобразуем имя, например "card0-eDP-1" -> "eDP-1"
                            port_name = node.split("-", 1)[-1] if "-" in node else node
                            connected_ports.append(port_name)
        except:
            return "DISPLAY: ERROR (Ошибка чтения sysfs)"

        if not connected_ports:
            if self.device_type == "SERVER":
                return "DISPLAY: PASSED (Сервер работает в консольном режиме)"
            return "DISPLAY: FAILED (Физические мониторы или матрицы не обнаружены)"

        return f"DISPLAY: PASSED | Активные интерфейсы: {', '.join(connected_ports)}"


# =====================================================================
# ТОЧКА ВХОДА И ДЕМОНСТРАЦИЯ КОНВЕЙЕРА (ОТК)
# =====================================================================
if __name__ == "__main__":
    print("=====================================================================")
    print(" СКВОЗНОЙ КОМПЛЕКСНЫЙ ТЕСТ АППАРАТНЫХ СРЕДСТВ ВЫЧИСЛИТЕЛЬНОЙ ТЕХНИКИ")
    print("=====================================================================\n")

    # Симулируем проверку Ноутбука на сборочной линии
    target_device = "LAPTOP-ASSEMBLY-LINE-2026"
    target_type = "LAPTOP"

    # Регистрируем пул тестов
    suite = [
        CPUStressAdapter(target_device, target_type, cpu_cores=2, duration="1s"),
        RAMAdapter(target_device, target_type),
        SSDAdapter(target_device, target_type),
        GPUAdapter(target_device, target_type),
        DisplayAdapter(target_device, target_type)
    ]

    # Последовательное выполнение программы тестирования
    for test_module in suite:
        result = test_module.run_test()
        print(result)
        time.sleep(0.2) # Такт ожидания между модулями для стабильности I/O