import serial
import time
import tkinter as tk
from tkinter import ttk
from datetime import datetime
import os



# --- Parámetros de configuración global ---
PORT = 'COM6'
BAUDRATE = 9600
TIMEOUT = 1
#LOG_FILE = f"debug_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
os.makedirs("debugs", exist_ok=True)
LOG_FILE = os.path.join("debugs", f"debug_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
os.makedirs("telemetría", exist_ok=True)


class ConsultApp:
    # --- Constructor principal de la clase ---
    def __init__(self, root):
        # Inicialización de atributos del objeto
        self.ser = None
        self.connected = False
        self.selected_params = []
        self.root = root
        self.root.title("Nissan Consult GUI")
        self.check_vars = {}
        self.verbose = tk.BooleanVar(value=False)

        # Variable para decidir si guardar en CSV
        self.save_to_csv = tk.BooleanVar(value=False)

        # Checkbutton para guardar o no en archivo CSV
        ttk.Checkbutton(
            root,
            text="Guardar datos en CSV",
            variable=self.save_to_csv,
            command=self.update_csv_mode
        ).pack(anchor='w', padx=5)

        self.running = False
        self.frame_timeout_count = 0
        self.frame_incomplete_count = 0
        self.fe_counter = 0  # Contador de FE consecutivos

        # --- Interfaz gráfica: controles principales ---
        ttk.Checkbutton(
            root,
            text="Mostrar mensajes en consola",
            variable=self.verbose,
            command=self.update_log_mode
        ).pack(anchor='w', padx=5)

        ttk.Button(root, text="🔌 Handshake ECU", command=self.connect).pack(fill='x', pady=2)
        ttk.Button(root, text="⚡ Forzar conexión", command=self.force_connection).pack(fill='x', pady=2)
        ttk.Button(root, text="▶️ Iniciar Consulta", command=self.start_query).pack(fill='x', pady=2)
        ttk.Button(root, text="⏹️ Detener Consulta", command=self.stop_query).pack(fill='x', pady=2)

        # Frame para la prueba de registro
        check_frame = ttk.LabelFrame(root, text="🔎 Comprobar Registro Individual")
        check_frame.pack(fill='x', padx=5, pady=5)

        ttk.Label(check_frame, text="Registro (hex):").pack(side='left', padx=5)
        self.reg_entry = ttk.Entry(check_frame, width=5)
        self.reg_entry.pack(side='left', padx=5)

        ttk.Button(check_frame, text="Check Registro", command=self.check_register).pack(side='left', padx=10)

        # --- Dashboard de variables en tiempo real con scroll ---
        dashboard_container = ttk.LabelFrame(root, text="📊 Dashboard Tiempo Real")
        dashboard_container.pack(fill='both', expand=True, padx=5, pady=5)

        # Canvas + Scrollbar
        canvas = tk.Canvas(dashboard_container)
        scrollbar = ttk.Scrollbar(dashboard_container, orient='vertical', command=canvas.yview)
        self.scrollable_frame = ttk.Frame(canvas)

        # Asociar el área desplazable
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=self.scrollable_frame, anchor='nw')
        canvas.configure(yscrollcommand=scrollbar.set)

        # Empaquetar canvas y scrollbar
        canvas.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        # Para mantener compatibilidad con código existente:
        self.dashboard_frame = self.scrollable_frame
        self.dashboard_vars = {}

        # --- Labels del dashboard ---
        labels = [
            "RPM CAS Pos (rpm)", "CAS Ref (rpm)", "MAF Voltage (mV)", "Coolant Temp (°C)",
            "O2 LH Sensor (mV)", "Vehicle Speed (km/h)", "Battery (V)", "TPS (mV)",
            "Injection Time (ms)", "Ignition Timing (° BTDC)", "AAC Valve (%)",
            "A/F Alpha LH (%)", "A/F Alpha LH (self) (%)",
            "Closed TPS", "Start Signal", "Park/Neutral", "Power Steering", "A/C Switch",
            "Fan Low", "Fan High", "VTC Solenoid", "Fuel Pump Relay", "A/C Relay",
            "EGR Solenoid", "IACV-FICD Solenoid", "WasteGate Solenoid", "P/Reg Control Valve"
        ]

        for i, name in enumerate(labels):
            ttk.Label(self.dashboard_frame, text=name + ":").grid(row=i, column=0, sticky='w', padx=2, pady=1)
            var = tk.StringVar()
            self.dashboard_vars[name] = var
            ttk.Label(self.dashboard_frame, textvariable=var, foreground='blue').grid(row=i, column=1, sticky='w', padx=2, pady=1)

        # Ajustar tamaño y posición de ventana
        self.root.update()
        current_height = self.root.winfo_height()
        self.root.geometry(f"280x{current_height}+0+0")  # Ancho fijo, altura calculada, esquina superior izquierda

        # Archivos de log y telemetría
        with open(LOG_FILE, 'w', encoding='utf-8') as f:
            f.write("⏱️ Inicio de sesión: " + datetime.now().isoformat() + "\n")

#        self.telemetry_file = f"telemetria_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
#        with open(self.telemetry_file, 'w', encoding='utf-8') as f:
#            f.write("time (s),RPM CAS Pos (rpm),CAS Ref (rpm),MAF Voltage (mV),Coolant Temp (°C),"
#                    "O2 LH Sensor (mV),Vehicle Speed (km/h),Battery (V),TPS (mV),Injection Time (ms),"
#                    "Ignition Timing (° BTDC),AAC Valve (%),A/F Alpha LH (%),A/F Alpha LH (self) (%),"
#                    "Closed TPS,Start Signal,Park/Neutral,Power Steering,A/C Switch,"
#                    "Fan Low,Fan High,VTC Solenoid,Fuel Pump Relay,A/C Relay,"
#                    "EGR Solenoid,IACV-FICD Solenoid,WasteGate Solenoid,P/Reg Control Valve,\n")

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self.scrollable_frame.bind_all("<MouseWheel>", _on_mousewheel)

    # --- Métodos de control del log ---
    def log(self, msg):
        print(msg)
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n")

    def update_log_mode(self):
        if self.verbose.get():
            self.log("🟢 Verbosidad activada: se mostrarán mensajes en consola.")
        else:
            print("🔇 Verbosidad desactivada.")

    def update_csv_mode(self):
        if self.save_to_csv.get():
            self.log("💾 Registro en CSV activado.")
        else:
            self.log("🛑 Registro en CSV desactivado.")

    # --- Métodos de conexión con la ECU ---
    def connect(self):
        try:
            if not self.ser:
                self.ser = serial.Serial(PORT, BAUDRATE, timeout=TIMEOUT)
                time.sleep(2)
                self.ser.reset_input_buffer()
                self.ser.reset_output_buffer()

            self.log("🤝 Enviando handshake...")
            self.ser.write(b'\xFF\xFF\xEF')
            ack = self.ser.read(1)

            if ack == b'\x10':
                self.log("✅ Comunicación con ECU establecida (ACK 0x10).")
                self.connected = True
            elif ack:
                self.log(f"ℹ️ Se recibió un byte inesperado ({ack.hex()}), pero se asume que la ECU ya estaba conectada.")
                self.connected = True
                # Mandar 0x30 dos veces con separación de 100 ms
                self.ser.write(b'\x30')
                time.sleep(0.1)
                self.ser.write(b'\x30')
                self.log("📴 Enviado 0x30 dos veces para detener cualquier stream activo.")
            else:
                self.log("❌ Handshake fallido. No se recibió respuesta.")
                self.connected = False

        except serial.SerialException as e:
            self.log(f"⚠️ Error de conexión serial: {e}")

    def force_connection(self):
        self.connected = True
        self.log("⚠️ Conexión forzada manualmente (sin handshake)")

    # --- Control del bucle de adquisición de datos ---
    def start_query(self):
        if not self.connected:
            self.log("⚠️ Primero debes establecer comunicación con la ECU.")
            return

        self.stop_query()
        time.sleep(0.5)
        self.ser.reset_input_buffer()

        # Si se va a guardar CSV, reiniciar tiempo y archivo
        if self.save_to_csv.get():
            self.first_log_time = None
            self.telemetry_file = os.path.join("telemetría", f"telemetria_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
#            self.telemetry_file = f"telemetria_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            with open(self.telemetry_file, 'w', encoding='utf-8') as f:
                f.write("Time (s),RPM CAS Pos (rpm),CAS Ref (rpm),MAF Voltage (mV),Coolant Temp (°C),"
                        "O2 LH Sensor (mV),Vehicle Speed (km/h),Battery (V),TPS (mV),Injection Time (ms),"
                        "Ignition Timing (° BTDC),AAC Valve (%),A/F Alpha LH (%),A/F Alpha LH (self) (%),"
                        "Closed TPS,Start Signal,Park/Neutral,Power Steering,A/C Switch,"
                        "Fan Low,Fan High,VTC Solenoid,Fuel Pump Relay,A/C Relay,"
                        "EGR Solenoid,IACV-FICD Solenoid,WasteGate Solenoid,P/Reg Control Valve\n")

        # Petición continua de registros
        command = bytes([
            0x5A, 0x00, 0x5A, 0x01, 0x5A, 0x02, 0x5A, 0x03,
            0x5A, 0x04, 0x5A, 0x05, 0x5A, 0x08, 0x5A, 0x09,
            0x5A, 0x0B, 0x5A, 0x0C, 0x5A, 0x0D, 0x5A, 0x13,
            0x5A, 0x14, 0x5A, 0x15, 0x5A, 0x16, 0x5A, 0x17,
            0x5A, 0x1A, 0x5A, 0x1C, 0x5A, 0x1E, 0x5A, 0x1F,
            0xF0,
        ])
        self.ser.write(command)

        # 👇 Calcula el número de registros
        self.num_requested_registers = (len(command) - 1) // 2

        self.log(f"📤 Petición de {self.num_requested_registers} registros enviada.")
        self.running = True
        self.root.after(100, self.read_loop)

    def stop_query(self):
        if self.ser:
            self.ser.write(b'\x30')
            found_cf = False
            for _ in range(3):
                time.sleep(1.0)
                data = self.ser.read_all()
                if data:
                    self.log(f"🔎 Buffer tras stop: {data.hex(' ')}")
                    if b'\xCF' in data:
                        found_cf = True
                        break
            if found_cf:
                self.log("✅ Stream detenido correctamente (0xCF detectado en buffer).")
            else:
                self.log("⚠️ No se detectó 0xCF tras enviar 0x30")
        self.running = False

    def read_loop(self):
        if not self.running:
            return

        frame = self.read_stream_frame()
        if frame and len(frame) >= 19:
            self.interpret_19_registers(frame)
        elif frame:
            self.log("⚠️ Trama recibida pero con longitud inesperada.")

        self.root.after(100, self.read_loop)  # Reprograma la siguiente lectura

    def read_stream_frame(self):
        try:
            raw = self.ser.read_all()
            if not raw:
                self.frame_timeout_count += 1
                self.log("⏱️ No se recibió ningún dato del buffer serial.")
                return None

            self.log(f"🔍 Dump de buffer: {raw.hex(' ')}")

            # Comprobación de 3 bytes 0xFE seguidos
            for byte in raw:
                if byte == 0xFE:
                    self.fe_counter += 1
                    self.log(f"🔄 Contador FE: {self.fe_counter}")
                    if self.fe_counter >= 3:
                        self.log("⚠️ Detectados tres bytes 0xFE consecutivos. Reiniciando stream...")
                        self.fe_counter = 0
                        self.stop_query()
                        self.start_query()
                        return None
                else:
                    self.fe_counter = 0

            # Limpieza de ACKs (A5 XX)
            clean = bytearray()
            i = 0
            while i < len(raw):
                if raw[i] == 0xA5 and i + 1 < len(raw):
                    i += 2
                else:
                    clean.append(raw[i])
                    i += 1

            frame_length = self.num_requested_registers + 2  # FF + len + data

            if len(clean) < frame_length:
                self.log("⚠️ Dump de datos insuficiente para buscar tramas completas")
                return None

            last_valid_frame = None
            i = 0
            while i <= len(clean) - frame_length:
                if clean[i] == 0xFF and clean[i + 1] == self.num_requested_registers:
                    full = clean[i:i + frame_length]
                    frame_data = full[2:]
                    last_valid_frame = frame_data
                    self.log(f"📱 Trama válida encontrada: {full.hex(' ')}")
                    i += frame_length
                else:
                    i += 1

            if last_valid_frame:
                return last_valid_frame
            else:
                self.frame_timeout_count += 1
                self.log("⚠️ No se encontró trama válida en el dump del buffer")
                return None

        except Exception as e:
            self.log(f"❌ Error durante lectura de trama: {e}")
            return None

    # --- Procesamiento de datos: interpretación de los 19 registros ---
    def interpret_19_registers(self, data):
        try:
            rpm = ((data[0] << 8) | data[1]) * 12.5
            cas_ref = ((data[2] << 8) | data[3]) * 8
            maf_voltage = data[5] * 5
            coolant = data[6] - 50
            o2_lh = data[7] * 10
            speed = data[8] * 2
            battery = data[9] * 80 / 1000
            tps = data[10] * 20
            dig13 = data[11]
            inj_time = ((data[12] << 8) | data[13]) / 100
            ign_timing = 110 - data[14]
            aac = data[15] / 2
            alpha_lh = data[16]
            alpha_lh_self = data[17]
            dig1e = data[18]
            dig1f = data[19]

            # Digital register 0x13
            bits13 = [
                ("Closed TPS", bool(dig13 & (1 << 0))),
                ("Start Signal", bool(dig13 & (1 << 1))),
                ("Park/Neutral", bool(dig13 & (1 << 2))),
                ("Power Steering", bool(dig13 & (1 << 3))),
                ("A/C Switch", bool(dig13 & (1 << 4))),
            ]

            # Digital register 0x1E
            bits1e = [
                ("Fan Low", bool(dig1e & (1 << 0))),
                ("Fan High", bool(dig1e & (1 << 1))),
                ("VTC Solenoid", bool(dig1e & (1 << 5))),
                ("Fuel Pump Relay", bool(dig1e & (1 << 6))),
                ("A/C Relay", bool(dig1e & (1 << 7))),
            ]

            # Digital register 0x1E
            bits1f = [
                ("EGR Solenoid", bool(dig1f & (1 << 0))),
                ("IACV-FICD Solenoid", bool(dig1f & (1 << 3))),
                ("WasteGate Solenoid", bool(dig1f & (1 << 5))),
                ("P/Reg Control Valve", bool(dig1f & (1 << 6))),
            ]

            # Guardar en CSV (sólo si está activado)
            if self.save_to_csv.get():
                now = time.time()
                if self.first_log_time is None:
                    self.first_log_time = now
                    elapsed = 0.0
                else:
                    elapsed = now - self.first_log_time

                # Crear fila con tiempo relativo en segundos (con decimales)
                row = [
                    f"{elapsed:.3f}",  # ⏱️ Time (s)
                    f"{rpm:.0f}", f"{cas_ref:.0f}", f"{maf_voltage}", f"{coolant}",
                    f"{o2_lh}", f"{speed}", f"{battery:.2f}", f"{tps}",
                    f"{inj_time:.2f}", f"{ign_timing}", f"{aac:.1f}", f"{alpha_lh}",
                    f"{alpha_lh_self}",
                    int(bool(dig13 & (1 << 0))),
                    int(bool(dig13 & (1 << 1))),
                    int(bool(dig13 & (1 << 2))),
                    int(bool(dig13 & (1 << 3))),
                    int(bool(dig13 & (1 << 4))),
                    int(bool(dig1e & (1 << 0))),
                    int(bool(dig1e & (1 << 1))),
                    int(bool(dig1e & (1 << 5))),
                    int(bool(dig1e & (1 << 6))),
                    int(bool(dig1e & (1 << 7))),
                    int(bool(dig1f & (1 << 0))),
                    int(bool(dig1f & (1 << 3))),
                    int(bool(dig1f & (1 << 5))),
                    int(bool(dig1f & (1 << 6)))
                ]

                with open(self.telemetry_file, 'a', encoding='utf-8') as f:
                    f.write(','.join(str(v) for v in row) + '\n')

            # Actualizar dashboard visual
            dash_values = {
                "RPM CAS Pos (rpm)": f"{rpm:.0f}",
                "CAS Ref (rpm)": f"{cas_ref:.0f}",
                "MAF Voltage (mV)": f"{maf_voltage}",
                "Coolant Temp (°C)": f"{coolant}",
                "O2 LH Sensor (mV)": f"{o2_lh}",
                "Vehicle Speed (km/h)": f"{speed}",
                "Battery (V)": f"{battery:.2f}",
                "TPS (mV)": f"{tps}",
                "Injection Time (ms)": f"{inj_time:.2f}",
                "Ignition Timing (° BTDC)": f"{ign_timing}",
                "AAC Valve (%)": f"{aac:.1f}",
                "A/F Alpha LH (%)": f"{alpha_lh}",
                "A/F Alpha LH (self) (%)": f"{alpha_lh_self}",
                "Closed TPS": "✅" if dig13 & (1 << 0) else "❌",
                "Start Signal": "✅" if dig13 & (1 << 1) else "❌",
                "Park/Neutral": "✅" if dig13 & (1 << 2) else "❌",
                "Power Steering": "✅" if dig13 & (1 << 3) else "❌",
                "A/C Switch": "✅" if dig13 & (1 << 4) else "❌",
                "Fan Low": "✅" if dig1e & (1 << 0) else "❌",
                "Fan High": "✅" if dig1e & (1 << 1) else "❌",
                "VTC Solenoid": "✅" if dig1e & (1 << 5) else "❌",
                "Fuel Pump Relay": "✅" if dig1e & (1 << 6) else "❌",
                "A/C Relay": "✅" if dig1e & (1 << 7) else "❌",
                "EGR Solenoid": "✅" if dig1f & (1 << 0) else "❌",
                "IACV-FICD Solenoid": "✅" if dig1f & (1 << 3) else "❌",
                "WasteGate Solenoid": "✅" if dig1f & (1 << 5) else "❌",
                "P/Reg Control Valve": "✅" if dig1f & (1 << 6) else "❌",
            }

            for k, v in dash_values.items():
                if k in self.dashboard_vars:
                    self.dashboard_vars[k].set(v)

            if self.verbose.get():
                self.log(f"🔁 RPM CAS Pos: {rpm:.0f} rpm")
                self.log(f"🧭 RPM CAS Ref: {cas_ref:.0f} rpm")
                self.log(f"💨 MAF Voltage: {maf_voltage} mV")
                self.log(f"🌡️  Coolant Temp: {coolant} °C")
                self.log(f"🧪 O2 LH Sensor: {o2_lh} mV")
                self.log(f"🚗 Vehicle Speed: {speed} km/h")
                self.log(f"🔋 Battery: {battery:.2f} V")
                self.log(f"🟢 TPS: {tps} mV")
                self.log(f"⏱️ Injection Time: {inj_time:.2f} ms")
                self.log(f"🔥 Ignition Timing: {ign_timing}° BTDC")
                self.log(f"💨 AAC Valve: {aac:.1f} %")
                self.log(f"🧬 A/F Alpha LH: {alpha_lh} %")
                self.log(f"🧬 A/F Alpha LH (self): {alpha_lh_self} %")

                self.log("🔘 Estado Digital Reg 0x13:")
                for name, state in bits13:
                    self.log(f"   - {name}: {'✅' if state else '❌'}")

                self.log("🔘 Estado Digital Reg 0x1E:")
                for name, state in bits1e:
                    self.log(f"   - {name}: {'✅' if state else '❌'}")

                self.log("🔘 Estado Digital Reg 0x1F:")
                for name, state in bits1f:
                    self.log(f"   - {name}: {'✅' if state else '❌'}")

        except Exception as e:
            self.log(f"❌ Error interpretando registros: {e}")

    def check_register(self):
        if not self.connected or not self.ser:
            self.log("⚠️ Primero debes conectar con la ECU.")
            return

        # 1. Enviar 0x30 para detener stream
        self.ser.write(b'\x30')
        self.log("📴 Enviando 0x30 para detener el stream...")
        time.sleep(0.3)
        response = self.ser.read_all()
        self.log(f"📥 Respuesta tras 0x30: {response.hex(' ')}")

        if b'\xCF' not in response:
            self.log("❌ No se recibió confirmación (0xCF). Cancelando operación.")
            return
        self.log("✅ Stream detenido correctamente.")

        # 2. Enviar 0x5A
        self.ser.write(b'\x5A')
        self.log("📤 Enviando cabecera 0x5A...")
        time.sleep(0.1)
        ack = self.ser.read(1)
        if ack != b'\xA5':
            self.log(f"❌ No se recibió ACK esperado (0xA5). Recibido: {ack.hex() if ack else 'nada'}")
            return
        self.log("✅ ACK (0xA5) recibido correctamente.")

        # 3. Obtener el registro desde la entrada
        reg_str = self.reg_entry.get().strip()
        try:
            reg = int(reg_str, 16)
            if not (0x00 <= reg <= 0xFF):
                raise ValueError
        except ValueError:
            self.log(f"⚠️ Valor inválido para el registro: '{reg_str}'. Introduce un hex de 00 a FF.")
            return

        # 4. Enviar registro y esperar respuesta
        self.ser.write(bytes([reg]))
        self.log(f"📨 Registro 0x{reg:02X} enviado. Esperando respuesta...")

        time.sleep(0.2)
        reply = self.ser.read(1)  # Esperamos solo 1 byte como respuesta simple

        if not reply:
            self.log("⏱️ No se recibió respuesta del registro.")
            return

        response_byte = reply[0]
        self.log(f"📬 Respuesta recibida: 0x{response_byte:02X}")

        # 5. Validación de respuesta
        if response_byte == 0xFE:
            self.log("❌ Registro no válido (0xFE recibido).")
        elif response_byte == reg:
            self.log("✅ Confirmación correcta (registro ^ 0x00).")
        else:
            self.log(f"⚠️ Respuesta inesperada. Se esperaba 0x{reg:02X}")

# --- Lanzamiento del programa principal ---
if __name__ == '__main__':
    root = tk.Tk()
    app = ConsultApp(root)
    root.mainloop()
