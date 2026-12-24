# han-laser

สร้างไฟล์ serial number (.txt) ให้ **Han's Laser Marking Control Software V4.0.1**
ใน template ตั้งค่า Serial เป็น **Obtained from files (Each Line)** แล้วโปรแกรม Han's จะอ่านทีละบรรทัด (1 บรรทัด = มาร์ก 1 ชิ้น)

- มีหลาย product (ตอนนี้มี **Ceramic Box** กับ **Lid**) แต่ละตัวมีรูปแบบ serial, template `.hs`, ไฟล์ `.txt` และรูปตำแหน่งมาร์กของตัวเอง
- ประวัติการสร้างทั้งหมดเก็บใน SQLite (`data/han_laser.db`) และกันไม่ให้ serial ซ้ำ
- มี UI (PySide6) และ CLI ให้ใช้

## ติดตั้ง (บน Windows PC ที่ต่อกับเครื่องมาร์ก)
```
git clone https://github.com/Piyawechs/han-laser.git
cd han-laser
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
ต้องมี Python 3.9 ขึ้นไป
`start_ui.bat` จะใช้ Python ใน `.venv` ของโปรเจกต์ก่อน ถ้าไม่มี `.venv` จึงใช้ `pythonw` ของเครื่อง

## เปิด UI
ดับเบิลคลิก `start_ui.bat` หรือ `han_laser_ui.pyw`
ครั้งแรกโปรแกรมจะสร้าง `config.json` จาก `config.example.json` ให้เอง

| หน้า | ใช้ทำอะไร |
|---|---|
| **Verify** (หน้าแรก) | เลือก EN, Shift, Part No., Workorder, iQR code → สแกน code ของชิ้นที่มาร์กแล้ว (เครื่องสแกน USB หรือกล้อง Dino-Lite) → ขึ้น **PASS** (เขียว) หรือ **FAIL** (แดง) และบันทึกทุกครั้ง |
| **Generate** | เลือก product → ดูรูปตำแหน่งมาร์กและ serial ตัวถัดไป → เลือก Part No. และ Workorder จาก FITS แล้วกรอกจำนวน → **Generate serial** (มีหน้ายืนยันก่อน) → **เปิด template** |
| **History** | ดูชุดที่สร้างไปแล้ว กรองตาม product หรือ lot ได้ ดับเบิลคลิกแถวเพื่อดูหรือ copy serial ทั้งชุด |
| **Settings** (Engineer mode) | แก้ชื่อ, รหัส AAA/FFF/PPP, รูปแบบ, path ของ template / .txt / รูป, วิธีเปิด template และเพิ่มหรือลบ product แล้วกด **บันทึก** |

### Verify (ตรวจหลังมาร์ก)
- เครื่องสแกน USB ทำงานเหมือนคีย์บอร์ด สแกนแล้วกด Enter ให้เอง โปรแกรมจะตรวจทันทีและล้างช่องรอสแกนตัวถัดไป
- **PASS** เมื่อ serial เคยถูก generate, ตรงกับ Part No. และ Workorder ที่เลือก และยังไม่เคย PASS มาก่อน
- **FAIL** จากการตรวจในเครื่อง เช่น
  - **ไม่พบในระบบ**: ไม่เคย generate
  - **ผิด Part No.** เมื่อ Part No. ที่เลือกไม่ตรงกับชุดที่สร้าง serial
  - **ผิด Workorder**: serial อยู่ใน Workorder อื่น
  - **ซ้ำ**: เคย PASS ไปแล้ว ข้อความจะบอกเวลาและ EN ของครั้งแรก
- **iQR code** เป็นค่าที่เลือกจาก dropdown (ไม่ได้สแกน) และบันทึกคู่กับ serial ทุกครั้ง
- ทุกการสแกนเก็บในตาราง `verifications` ของ SQLite บันทึกเวลา, ค่าที่สแกนได้, serial, product, EN, Shift, Part No., Workorder, iQR, ผล และสาเหตุ
- รายการใน dropdown (EN, Shift, iQR code) Engineer ตั้งได้ที่หน้า Settings → แท็บ "Verify และทั่วไป" บรรทัดละ 1 รายการ
- Generate และ Verify ใช้รายการ Part No. และ Workorder จาก FITS Production เสมอ รวมถึงโหมด Engineer และเมื่อปิดการส่ง log
- เลือก Part No. เพื่อโหลด Workorder ของชิ้นส่วนนั้น กด **Refresh FITS** เพื่อโหลดรายการใหม่ หากโหลดไม่ได้จะสร้าง serial หรือสแกนไม่ได้
- Part No. แยกจาก product และรหัส PPP ส่วน Workorder คือ Lot ของชุดที่สร้าง

### โหมดกล้อง Dino-Lite (อ่าน DataMatrix ต่อเนื่อง)
หน้า Verify เลือก **รับค่าจาก**: **เครื่องสแกน USB** หรือ **กล้อง Dino-Lite** สลับได้ตลอด โปรแกรมจำว่าใช้แบบไหนไว้ใน `config.json`
- เลือกกล้องแล้วจะมีภาพจากกล้องด้านขวา วางชิ้นงานใต้กล้อง อ่านได้แล้วตรวจทันที (ไม่ต้องกดอะไร)
- ชิ้นที่ยังวางอยู่จะ**ไม่ตรวจซ้ำ** ต้องเอาออกจากกล้องก่อน (ไม่เห็น ~15 เฟรม) ถ้าวางชิ้นเดิมกลับมาจะตรวจอีกครั้งและขึ้น "ซ้ำ"
- ชิ้นงานมีหลาย code ได้: ส่งไป verify เฉพาะ code ที่ตรง **Serial regex** (กรอบเขียว) code อื่นเป็นกรอบส้มและไม่ถูกตรวจ
- ถ้ายังไม่เลือก EN / Shift / Part No. / Workorder / iQR หรือกำลังส่ง FITS จะรอ แล้วตรวจชิ้นที่วางอยู่เมื่อพร้อม
- **ต้องปิด DinoCapture2 ก่อน** เพราะกล้องเปิดได้ทีละโปรแกรม ถ้าเปิดกล้องไม่ได้จะขึ้นข้อความสีแดงและปุ่ม **เชื่อมต่อกล้องใหม่**

ตั้งค่าที่ Settings → "Verify, FITS และทั่วไป" → **กล้อง Dino-Lite**
- **กล้อง** (dropdown):
  - **อัตโนมัติ** = กล้องตัวแรกที่ชื่อมีคำว่า Dino (ไม่ไปเปิดกล้องในตัวโน้ตบุ๊ก)
  - **เครื่องที่มี Dino หลายตัว**: เลือกตัวที่จะใช้ (รุ่นเดียวกันจะขึ้นว่า "ตัวที่ 1", "ตัวที่ 2") กด **ดูภาพ** เพื่อถ่ายภาพจากกล้องนั้นดูว่าเป็นตัวไหน แล้วกด **บันทึก**
  - โปรแกรมจำกล้องตาม **USB port** (DevicePath ของ Windows) ไม่ใช่ลำดับ index จึงยังได้ตัวเดิมแม้ลำดับเปลี่ยน แต่**ถ้าย้ายสายไป port อื่นต้องเลือกใหม่**
  - ถ้าไม่เจอกล้องที่เลือกไว้ (ถอดออก/ย้าย port) จะขึ้นข้อความแดงในหน้า Verify และ**ไม่เปิดกล้องตัวอื่นแทน** ใน dropdown จะขึ้นเป็น "(ไม่ได้เสียบ) ..."
  - กด **รีเฟรช** หลังเสียบหรือถอดกล้อง
- **Serial regex**: ว่างไว้ = ขึ้นต้นด้วย AAA+FFF+PPP ของ product (เช่น `^(?:3853830D3|385383LID)`) ไม่สนตัวพิมพ์เล็ก/ใหญ่

ติดตั้ง package ของกล้อง (อยู่ใน `requirements.txt` แล้ว ถ้าติดตั้งก่อนหน้านี้ให้รันอีกครั้ง):
`.venv\Scripts\pip install -r requirements.txt`
ใช้ `opencv-python-headless` (ห้ามลง `opencv-python` ใน `.venv` เดียวกัน เพราะมี Qt ของตัวเองซึ่งชนกับ PySide6)
ถ้าไม่ได้ติดตั้ง ยังใช้เครื่องสแกน USB ได้ตามปกติ
ตัวอ่านกล้อง `dm_reader.py` คัดลอกมาจาก repo `dino_capture` (ใช้ทดลองกล้องแยกได้)

### FITS (handshake + log หลัง verify)
ถ้าเปิดใช้ใน Settings แต่ละชิ้นที่**ตรวจในเครื่องผ่าน**จะทำต่อตามลำดับนี้:
1. ส่ง FITS **handshake** (model, operation, serial)
2. ถ้า handshake ผ่าน ส่ง **log** ตาม parameter ที่ตั้งไว้ ได้ PASS เมื่อผ่านครบ

ชิ้นที่ตรวจในเครื่องไม่ผ่าน (ไม่พบ / ผิด Part No. / ผิด Workorder / ซ้ำ) จะไม่ถูกส่งไป FITS

ถ้า FITS ปฏิเสธ หรือเน็ตล่ม / FITS ไม่ตอบ จะขึ้น **FAIL** และมีปุ่ม **ส่ง FITS ซ้ำ** หรือดับเบิลคลิกแถวนั้นในตาราง
ถ้า handshake ผ่านไปแล้ว การส่งซ้ำจะส่งแค่ log
ผลของ handshake และ log จะบันทึกลง DB คู่กับการสแกน (คอลัมน์ `fits_handshake`, `fits_log`, `fits_message`)

**ติดตั้ง**
- โปรแกรมมี FITS client ใน `vendor/` หากติดตั้ง wheel ไว้ใน `.venv` โปรแกรมจะใช้รุ่นนั้นก่อน
- คัดลอก `.env.example` เป็น `.env` ในโฟลเดอร์ han-laser แล้วกรอกค่าจริง (FITS_URL, FITS_PROJECT_ID, FITS_USER, FITS_PASSWORD, FITS_REVISION)
  - โปรแกรมอ่าน `.env` เองตอนเปิด (ทั้ง UI และ CLI) ค่าใน `.env` ชนะตัวแปรที่ตั้งไว้ใน Windows
  - ค่าที่ยังเป็น `<...>` นับว่ายังไม่ได้ตั้ง แก้ `.env` แล้วต้องเปิดโปรแกรมใหม่
  - `.env` อยู่ใน .gitignore ห้าม commit
- Settings → "Verify, FITS และทั่วไป" → ตั้งค่า **Model**, **Operation** และ **Parameters** (บรรทัดละ `ชื่อ parameter = ค่า` เรียงตามลำดับใน FITS)
  - ส่วน "การเชื่อมต่อ" แสดงว่าตั้ง FITS_* ครบหรือยัง แต่ไม่แสดงค่าจริง
- ค่าคงที่ที่ใช้ได้ในช่อง Parameters: `NA` (ส่งข้อความ NA), `-` (ส่งเครื่องหมาย -), `blank` (ส่งค่าว่าง) เช่น `Failure code = NA`
- สำหรับรายการจาก FITS ให้ใช้ FITS client ที่รองรับ `query_table` แล้วกรอก **Model**, **Query operation**, **Part No. query** (`pn_query`) และ **Workorder query** (`wo_query`) ใน Settings จากนั้นกดบันทึก ระบบใช้ `FITS_REVISION` จาก `.env`
- ค่า `wo_pn` ใน log มาจาก Part No. ของชุดที่สร้าง serial แม้ส่งซ้ำ
- ก่อนเปิดโปรแกรมรุ่นนี้ ให้ลบคีย์ `workorders` และ `workorder_pn` จาก `config.json` เดิม ระบบเพิ่มคอลัมน์ Part No. ในฐานข้อมูลให้อัตโนมัติ ชุดเก่าที่ไม่มี Part No. จะตรวจไม่ผ่าน

**โหมด Engineer (TEST)** เลือกได้ที่ช่อง "โหมด" ในหน้า Verify ต้องใส่รหัส Engineer
- สแกน SN ปกติ แล้วโปรแกรมเติม `_test` ให้เอง เช่น `3853830D3265300001` → `3853830D3265300001_test`
- ส่งไป **FITS TEST endpoint** จริง
  - ใช้ `FITS_TEST_URL` ถ้าตั้งไว้ ถ้าไม่ตั้งจะใช้ TEST URL ที่มากับ fits_client
  - ใช้ `FITS_TEST_USER`, `FITS_TEST_PASSWORD`, `FITS_TEST_PROJECT_ID`, `FITS_TEST_REVISION` ใน `.env` ถ้าตั้งไว้ ถ้าไม่ตั้งจะใช้ FITS_* ตัวปกติ
- ยังเช็กว่า serial มีในระบบและตรง Part No. และ Workorder แต่**ไม่เช็กซ้ำ** (ทดลองซ้ำได้) และไม่นับรวมในยอดผ่านของ Workorder
- ในประวัติขึ้นเป็น `PASS TEST` / `FAIL TEST`
- โหมด Operator ไม่รับ SN ที่ลงท้าย `_test`
- กด "ออกจาก Engineer mode" แล้วจะกลับเป็นโหมด Operator

### Engineer mode
- หน้า Settings ถูกล็อกไว้ ต้องกด **เข้าสู่ Engineer mode** แล้วใส่รหัสผ่าน
- ครั้งแรกที่ยังไม่มีรหัส โปรแกรมจะให้ตั้งรหัสใหม่ (อย่างน้อย 4 ตัว)
- เปลี่ยนรหัสได้ที่ปุ่ม **เปลี่ยนรหัสผ่าน Engineer** ในหน้า Settings
- กด **ออกจาก Engineer mode** ที่มุมขวาล่าง หรือปิดโปรแกรม จะกลับไปล็อก (การแก้ที่ยังไม่บันทึกจะหาย)
- รหัสเก็บใน `config.json` เป็น hash (`engineer_password`) ไม่เก็บรหัสจริง
- **ลืมรหัส:** ปิดโปรแกรม แล้วลบค่าใน `"engineer_password"` ของ `config.json` ให้เป็น `""` จากนั้นเปิดใหม่และตั้งรหัสใหม่
- ระบบนี้กันไม่ให้ operator แก้การตั้งค่าโดยไม่ตั้งใจ ไม่ได้กันคนที่แก้ไฟล์ `config.json` ได้โดยตรง

## ตั้งค่า template ใน Han's (ทำครั้งเดียวต่อ product)
1. ดับเบิลคลิก object barcode หรือ text เพื่อเปิด Barcode setup → เลือก **Serial** → กด **Set...**
2. ในหน้า Serial setup เลือก **Obtained from files (Each Line)** → กด **Set...** → เลือกไฟล์ `.txt` ของ product นั้น (ตรงกับช่อง "ไฟล์ serial .txt" ในหน้า Settings)
3. กด OK แล้ว Save template (.hs)

## รูปแบบ serial
> config.json รุ่นเก่าที่ใช้ช่อง `prefix` โหลดไม่ได้อีกแล้ว ให้แก้ **เฉพาะส่วน `products`**: ลบ `prefix` แล้วเพิ่ม `assembler_code` / `fabrication_code` / `part_code` กับ `serial_format` ใหม่ หรือวางบล็อก product จาก `config.example.json` ห้ามลบทั้งไฟล์ เพราะมีรายการ EN/FITS และรหัสผ่าน Engineer อยู่ด้วย
> เปลี่ยน PPP (P/N) ใน Settings แล้วเลขลำดับเริ่ม `00001` ใหม่เอง และกลับมาใช้ P/N เดิมจะนับต่อ ทุกรหัสต้องยาว 3 ตัว

ช่องรูปแบบใช้ Python format และมีตัวแปรให้ใช้ดังนี้:
- `{aaa}` `{fff}` `{ppp}` รหัสผู้ประกอบ (AAA), รหัสผู้ผลิต (FFF) และรหัส P/N (PPP) ของ product ตั้งแยกกันเป็น 3 ช่องใน Settings (ตัวอักษร/ตัวเลขเท่านั้น)
- `{date:%y%m}` (วันที่ตามรูปแบบ strftime)
- `{yy}` ปี ISO สองหลักท้าย และ `{ww}` สัปดาห์ ISO สองหลัก ณ วันที่สร้าง serial
- `{seq:04d}` (เลขลำดับ ต้องมีเสมอ)

| Product | รูปแบบ | ตัวอย่าง | เริ่มเลขใหม่ |
|---|---|---|---|
| Ceramic Box | `{aaa}{fff}{ppp}{yy}{ww}{seq:05d}` | `3853830D3265300001` | เมื่อเริ่ม P/N ใหม่ |
| Lid (ค่าสมมติ รอยืนยัน) | `{aaa}{fff}{ppp}{yy}{ww}{seq:05d}` (PPP = `LID` สมมติ) | `385383LID265300001` | เมื่อเริ่ม P/N ใหม่ |

Ceramic Box ใช้ serial 18 ตัวอักษร `AAAFFFPPPYYWWNNNNN` โดย AAA = `385` (Assembler Supplier Code), FFF = `383` (Fabrication Supplier Code) และ PPP = `0D3` (Part Number Code) แยกเป็น 3 ช่องในหน้า Settings
วันที่ 31 ธ.ค. 2026 และ 1 ม.ค. 2027 อยู่ในสัปดาห์ ISO เดียวกัน จึงใช้ `2653` ทั้งคู่ ให้ตั้ง 2D DataMatrix ให้เข้ารหัส serial เดียวกับข้อความที่มาร์ก

**สร้าง product แยกหนึ่งรายการต่อ P/N** โดยใช้ ID ใหม่และตั้ง `seq_reset` เป็น `never` แต่ละ P/N มี Part ID ของตัวเอง ตั้งแต่ `00001` ถึง `99999` นับต่อเนื่องข้ามสัปดาห์ เดือน และปี เมื่อกลับมาใช้ P/N เดิมให้เลือก product เดิมเพื่อนับต่อ

ค่า "เริ่มเลขใหม่" (`seq_reset`) ต้องสอดคล้องกับวันที่ในรูปแบบ:
- มี `%y%m` ให้ใช้ `monthly`
- มี `%y%m%d` ให้ใช้ `daily`
- นับต่อเนื่องแม้วันที่เปลี่ยน หรือไม่มีวันที่ ให้ใช้ `never`

ถ้าไม่สอดคล้องกัน เลขจะซ้ำ และโปรแกรมจะไม่ยอมสร้าง

## รูปตำแหน่งมาร์ก
`images/ceramic_box.png` กับ `images/lid.png` เป็น**รูปจำลอง** (วาดด้วย `tools/make_sample_images.py`)
ถ้าจะเปลี่ยนเป็นรูปจริง ให้ไปที่หน้า Settings → ช่อง "รูปตำแหน่งมาร์ก" → Browse แล้วกดบันทึก ไม่ต้องแก้โค้ด

## CLI
```
python han_laser.py status                                  # serial ตัวถัดไปของทุก product
python han_laser.py -p ceramic_box generate -n 100 --lot LOT001 --part-no DEMO-1
python han_laser.py -p lid launch                           # เปิด template ของ lid
python han_laser.py -p lid run -n 50 --lot LOT002 --part-no DEMO-2           # generate แล้ว launch
```

## ไฟล์ข้อมูล (`data/`, ไม่อยู่ใน git)
- `han_laser.db`: SQLite มีตาราง `batches` (แต่ละครั้งที่สร้าง) และ `serials` (ทุกตัว ซ้ำไม่ได้)
- `archive/`: สำเนาไฟล์ .txt เดิมก่อนถูกเขียนทับ

ไฟล์ serial `.txt` อยู่ที่ `serial/` ในโฟลเดอร์โปรเจกต์ (ค่าเริ่มต้น) และไม่อยู่ใน git ใน Serial setup ของ template ให้ชี้มาที่ไฟล์ในโฟลเดอร์นี้ หรือเปลี่ยน path ในหน้า Settings

การ generate ทำใน transaction ถ้าเขียนไฟล์ .txt ไม่สำเร็จ จะไม่มีอะไรถูกบันทึกลง DB
ไฟล์ `history.csv` และ `state.json` ของเวอร์ชันก่อนเลิกใช้แล้ว ลบทิ้งได้

## ข้อควรระวัง
- ถ้าสร้างไฟล์ใหม่ทับไฟล์เดิมระหว่างที่โปรแกรม Han's ยังเปิดอยู่ ต้องเช็กว่าตัวชี้บรรทัดรีเซ็ตกลับไปบรรทัดแรกหรือไม่
- ถ้าตัวอักษรเพี้ยน ให้ลองเปลี่ยน Encoding ในหน้า Settings

## เทสต์
```
python -m unittest discover -s tests -v       # เทสต์ UI จะถูกข้ามถ้าไม่มี PySide6
```

## สร้างและติดตั้ง exe

1. บนเครื่อง Windows ที่มี Python 3.12 ให้รัน `build.bat` เพื่อทดสอบและสร้างโปรแกรมใน `dist\HanLaser`
2. คัดลอกทั้งโฟลเดอร์ไปยังตำแหน่งที่เขียนไฟล์ได้บนเครื่องใช้งาน หากดาวน์โหลด ZIP ให้คลิกขวา → Properties → เลือก Unblock (ถ้ามี) → Apply ก่อนแตกไฟล์
3. คัดลอก `.env.example` เป็น `.env` ข้าง `HanLaser.exe` แล้วกรอกค่า FITS ของเครื่อง เมื่อเปิดครั้งแรก โปรแกรมจะสร้าง `config.json` จาก `config.example.json` โดยเก็บข้อมูลใน `data/` เลขลำดับใน `serial/` และรูปตำแหน่งมาร์กใน `images/` ข้าง exe
4. เมื่ออัปเดต ให้ปิดโปรแกรม สำรองโฟลเดอร์เดิม แล้วนำ `config.json`, `.env`, `data/`, `serial/` และรูปที่ปรับเองใน `images/` ไปไว้ในโฟลเดอร์รุ่นใหม่ก่อนเปิดใช้งาน

## วิธีเปิด template (`launch_mode`)

ค่าเริ่มต้นคือ `explorer` ปุ่ม **เปิด template** สั่ง `explorer.exe "<path template>"` ซึ่งให้ผลเหมือนกด Win+R แล้ววาง path หรือดับเบิลคลิกไฟล์ `.hs` (ใช้ environment และ working directory ของ Explorer)

ถ้าเครื่องไหนต้องเปิด HLM.exe ตรง ๆ ให้เลือก "เปิด HLM.exe ตรง ๆ" ในหน้า Settings (`launch_mode: "direct"`) แล้วใส่ path ของ HLM.exe ในช่อง "โปรแกรมมาร์ก" (ถ้าเว้นว่าง จะใช้โปรแกรมที่ Windows ผูกกับ `.hs`) โดยบน Windows รุ่นที่ทดสอบ วิธีนี้ทำให้ HLM.exe ปิดตัวเองหลังเปิด จึงไม่แนะนำ

## คู่มือ (PDF)
คู่มือภาษาไทย 2 เล่มอยู่ใน `docs/manual/`: `HanLaser_Manual_Operator_TH.pdf` (พนักงานหน้าเครื่อง) และ `HanLaser_Manual_Engineer_TH.pdf` (Engineer)
สร้างใหม่ด้วย `python docs/manual/tools/screenshots.py docs/manual/img` (ภาพหน้าจอจากข้อมูลจำลองเท่านั้น ใช้ PySide6 แบบ offscreen) แล้ว `python docs/manual/tools/build_pdf.py` (ต้องมี weasyprint) ห้ามใส่ค่า FITS จริงลงในคู่มือหรือภาพ
