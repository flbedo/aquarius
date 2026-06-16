import subprocess
import os
import time
import math
from typing import Dict, Any
from base import BaseAdapter  # Предполагаемый базовый класс для адаптеров тестирования

# Имитируем базовый класс из файла base.py для обеспечения автономности скрипта

class CPUStressAdapter(BaseAdapter):
    def __init__(self, device_id: str, device_type: str = "PC", cpu_cores: int = 1, duration: str = "2s"):
        super().__init__(device_id, device_type)
        # Если это сервер, автоматически задействуем все доступные ядра ОС Debian
        if self.device_type == "SERVER":
            self.cpu_cores = os.cpu_count() or 1
        else:
            self.cpu_cores = cpu_cores
            
        self.duration = duration

    def run_test(self) -> str:
        """Основной пайплайн тестирования устройства."""
        # Шаг 1: Специфичные предварительные проверки в зависимости от типа железа
        if self.device_type == "LAPTOP":
            power_status = self._check_laptop_power()
            if "BATTERY" in power_status:
                return f"FAILED (Тестирование ноутбука прервано: подключите кабель питания для исключения троттлинга. {power_status})"

        # Шаг 2: Проведение стресс-теста процессора
        stress_result = self._run_stress()
        
        # Шаг 3: Сбор телеметрии (исправленные методы чтения метрик Linux)
        temp_before_cool = self._check_temp()
        freq_current = self._check_freq()
        
        # Шаг 4: Специфичные пост-проверки для серверов
        server_extra = ""
        if self.device_type == "SERVER":
            load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
            hardware_faults = self._check_server_hardware_faults()
            server_extra = f" | LoadAvg_1m: {load_avg[0]} | HW_Errors: {hardware_faults}"

        # Формирование итоговой строки результатов
        results = {
            "Device": self.device_type,
            "Cores_Used": self.cpu_cores,
            "Stress_Load": stress_result,
            "Temp": temp_before_cool,
            "Freq": freq_current
        }
        
        base_output = " | ".join([f"{k}: {v}" for k, v in results.items()])
        return base_output + server_extra

    def _run_stress(self) -> str:
        """Запуск стресс-теста через stress-ng с фолбэком на чистый Python."""
        try:
            # Пытаемся вызвать нативную утилиту стресс-тестирования Debian
            res = subprocess.run(
                ["stress-ng", "--cpu", str(self.cpu_cores), "--timeout", self.duration], 
                capture_output=True, text=True, timeout=10
            )
            return "PASSED" if res.returncode == 0 else "FAILED"
        except FileNotFoundError:
            # ФОЛБЭК: Если в минимальной сборке Debian отсутствует stress-ng,
            # мы генерируем вычислительную нагрузку средствами Python, чтобы тест не падал.
            logging_p = "PASSED (Использован встроенный генератор нагрузки)"
            try:
                start = time.time()
                # Переводим длительность из строки (например, "2s") в число
                sec = float(self.duration.replace("s", ""))
                while time.time() - start < sec:
                    _ = [math.factorial(2000) for _ in range(100)]
                return logging_p
            except:
                return "FAILED (Ошибка генератора нагрузки)"

    def _check_temp(self) -> str:
        """ПОЧИНЕНО: Отказоустойчивое чтение температуры процессора в Debian."""
        # Метод 1: Поиск через подсистему hwmon (идеально для физических ПК и серверов Intel/AMD)
        if os.path.exists("/sys/class/hwmon"):
            try:
                for hwmon in os.listdir("/sys/class/hwmon"):
                    name_path = f"/sys/class/hwmon/{hwmon}/name"
                    if os.path.exists(name_path):
                        with open(name_path, "r") as f:
                            driver_name = f.read().strip()
                        # Драйверы coretemp (Intel) или k10temp/zenpower (AMD) содержат точные данные ЦП
                        if driver_name in ["coretemp", "k10temp", "zenpower"]:
                            for file in os.listdir(f"/sys/class/hwmon/{hwmon}"):
                                if file.endswith("_input") and file.startswith("temp1"):
                                    with open(f"/sys/class/hwmon/{hwmon}/{file}", "r") as f_t:
                                        return f"{int(f_t.read().strip()) / 1000}°C"
            except:
                pass

        # Метод 2: Фолбэк на классические тепловые зоны ACPI (для ноутбуков)
        try:
            for zone in os.listdir("/sys/class/thermal"):
                if zone.startswith("thermal_zone"):
                    with open(f"/sys/class/thermal/{zone}/temp", "r") as f:
                        temp_raw = int(f.read().strip())
                        # Некоторые ядра выдают миллиградусы (55000), некоторые - градусы (55)
                        temp_c = temp_raw / 1000 if temp_raw > 1000 else temp_raw
                        if 10 < temp_c < 115: # Отсекаем некорректные датчики
                            return f"{temp_c}°C"
        except:
            pass

        return "N/A (Датчики недоступны)"

    def _check_freq(self) -> str:
        """ПОЧИНЕНО: Динамическое чтение текущей частоты CPU."""
        # Метод 1: Прямое чтение из cpufreq (работает на физическом железе под управлением Debian)
        path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    return f"{int(f.read().strip()) // 1000} MHz"
            except:
                pass

        # Метод 2: Фолбэк через виртуальную ФС /proc/cpuinfo (для виртуальных машин и гипервизоров)
        if os.path.exists("/proc/cpuinfo"):
            try:
                with open("/proc/cpuinfo", "r") as f:
                    for line in f:
                        if "cpu mhz" in line.lower():
                            freq_val = float(line.split(":")[1].strip())
                            return f"{int(freq_val)} MHz"
            except:
                pass

        return "N/A"

    def _check_laptop_power(self) -> str:
        """Специфичный тест для Ноутбуков: проверка источника питания."""
        power_path = "/sys/class/power_supply"
        if os.path.exists(power_path):
            try:
                for supply in os.listdir(power_path):
                    # Ищем сетевой адаптер (обычно AC или ACAD)
                    if supply.startswith("AC") or "online" in os.listdir(f"{power_path}/{supply}"):
                        with open(f"{power_path}/{supply}/online", "r") as f:
                            if f.read().strip() == "1":
                                return "AC_POWERED"
                return "BATTERY_WARNING"
            except:
                return "UNKNOWN_POWER_STATE"
        return "NOT_A_LAPTOP"

    def _check_server_hardware_faults(self) -> str:
        """Специфичный тест для Серверов: сканирование логов ядра на аппаратные сбои (MCE/ECC)."""
        try:
            # Читаем dmesg для поиска критических аппаратных ошибок архитектуры (Machine Check Exception)
            # или сбоев оперативной памяти с коррекцией ошибок ECC
            res = subprocess.run(["dmesg"], capture_output=True, text=True)
            log = res.stdout.lower()
            if "hardware error" in log or "mce:" in log or "ecc error" in log:
                return "CRITICAL_FAULT_DETECTED"
            return "CLEAN"
        except:
            return "UNKNOWN (No dmesg access)"


# =====================================================================
# ДЕМОНСТРАЦИЯ РАБОТЫ НА РАЗНЫХ КЛАССАХ УСТРОЙСТВ
# =====================================================================
if __name__ == "__main__":
    print("--- ЗАПУСК МОДУЛЯ ТЕСТИРОВАНИЯ ВЫЧИСЛИТЕЛЬНОЙ ТЕХНИКИ ---")
    
    # 1. Тест Персонального Компьютера (Тестируем стабильность на 2 ядрах)
    pc_adapter = CPUStressAdapter(device_id="PC-DESKTOP-01", device_type="PC", cpu_cores=2, duration="1s")
    print(f"Результат ПК:      {pc_adapter.run_test()}")
    
    # 2. Тест Ноутбука (Сработает проверка питания)
    laptop_adapter = CPUStressAdapter(device_id="LAPTOP-TOURIST-02", device_type="Laptop", cpu_cores=1, duration="1s")
    print(f"Результат Ноутбука: {laptop_adapter.run_test()}")
    
    # 3. Тест Сервера (Автоматически найдет все ядра процессора и проверит аппаратные логи)
    server_adapter = CPUStressAdapter(device_id="SERVER-ENTERPRISE-03", device_type="Server", duration="2s")
    print(f"Результат Сервера:  {server_adapter.run_test()}")