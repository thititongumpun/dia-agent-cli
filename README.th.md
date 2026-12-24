# diactl

**ให้ AI ใช้ Dia ที่คุณเปิดอยู่ โดยไม่ต้องแย่งเมาส์กัน**

[English](README.md)

`diactl` เปิดแท็บเบื้องหลังใน [Dia](https://www.diabrowser.com) ให้ Claude Code, Codex หรือ AI ตัวไหนก็ได้ที่รัน shell ได้ ระหว่างนั้นคุณทำงาน ท่องเว็บ หรือเล่นเกมต่อได้เลย เมาส์ไม่ขยับและหน้าต่างไม่เด้งขึ้นมา

```sh
diactl open https://example.com
diactl snapshot            # - link "Learn more" [@e1]
diactl click @e1
diactl read
diactl close
```

โปรเจกต์นี้ไม่เป็นทางการ และไม่เกี่ยวข้องกับ The Browser Company แจกให้ใช้ตามสภาพ ไม่รับปากเรื่องซัพพอร์ต และอาจใช้ไม่ได้เมื่อ Dia อัปเดต

## อ่านก่อนติดตั้ง

**AI จะทำทุกอย่างในนามของคุณ** มันอ่านและใช้ทุกเว็บที่คุณล็อกอินไว้ใน Dia ได้ ทั้งอีเมล ร้านค้า และโซเชียล skill ที่แถมไปสั่งให้ AI ถามก่อนโพสต์ ซื้อ ลบ หรือเปลี่ยนการตั้งค่า แต่เป็นแค่คำสั่ง ไม่ใช่ตัวล็อก ติดตั้งเฉพาะเมื่อคุณไว้ใจ AI ที่ใช้อยู่

extension ต้องใช้สิทธิ์ `debugger` ซึ่งควบคุมหน้าเว็บได้เต็มที่ ตอน AI ทำงาน Dia อาจขึ้นแถบว่ากำลัง debug

## ใช้กับอะไรได้บ้าง

| | |
|---|---|
| Dia บน Windows 11 และ AI อยู่ใน WSL | ใช้จริงอยู่ ทดสอบกับ Dia 1.12 และ WSL แบบ mirrored networking |
| Dia บน Windows 11 และ AI อยู่บน Windows | ชุดเทสต์ผ่านกับ Chrome for Testing 159 แต่ยังไม่ได้ลองกับ Dia จริง |
| Dia บน macOS | ยังไม่ได้ทดสอบ อาจใช้ได้ ถ้าลองแล้วเล่าให้ฟังได้ |

ต้องมี Python 3.10 ขึ้นไป ไม่ต้องลงแพ็กเกจเพิ่ม

## ติดตั้ง

```sh
git clone https://github.com/thititongumpun/dia-agent-cli
cd dia-agent-cli
python3 diactl setup       # บน Windows: python diactl setup
```

จากนั้นทำใน Dia ครั้งเดียว:

1. เปิด `chrome://extensions` แล้วเปิด **Developer mode**
2. กด **Load unpacked** แล้วเลือกโฟลเดอร์ที่ `setup` บอก
3. รัน `diactl status` ถ้าขึ้น `connected to Dia` คือใช้ได้แล้ว

`setup` จะวางคำสั่ง `diactl` ไว้ใน `~/.local/bin` และวาง skill ให้ AI ไว้ใน `~/.agents/skills` กับ `~/.claude/skills` อย่าลบโฟลเดอร์ที่ clone มา เพราะคำสั่งรันจากที่นั่น

ลองบอก AI ว่า *"ใช้ diactl เปิด GitHub notifications ของฉัน แล้วสรุปให้หน่อย"*

ดูคำสั่งทั้งหมดได้ด้วย `diactl --help` หรือใน [README ภาษาอังกฤษ](README.md#commands)

**ยังทำไม่ได้:** อัปโหลดไฟล์ เอาเมาส์ชี้หรือลากวาง และเนื้อหาใน iframe ส่วน Dia ต้องเปิดอยู่ จึงไม่ใช่ headless

## ความปลอดภัย

- ตัวกลางรับคำสั่งจากในเครื่องคุณเท่านั้น และทุกคำสั่งต้องมีรหัสที่ `setup` สุ่มให้ หน้าเว็บจึงแอบสั่งไม่ได้ แต่โปรแกรมอื่นที่รันด้วยบัญชีผู้ใช้ของคุณอ่านรหัสนี้ได้
- diactl ไม่มีเซิร์ฟเวอร์ของตัวเองและไม่เก็บสถิติ แต่สิ่งที่ AI อ่านจะถูกส่งไปยังบริการ AI ที่คุณใช้
- ถ้าปุ่มถูกบัง หรือหน้าเว็บขยับตอนกำลังกด `diactl` จะไม่กด

## อัปเดต

```sh
git pull && python3 diactl setup
```

ถ้าไฟล์ใน `extension/` เปลี่ยน ให้กดลูกศรรีโหลดที่ "diactl bridge" ใน `chrome://extensions`

## ถอนการติดตั้ง

1. ลบ "diactl bridge" ใน `chrome://extensions`
2. รัน `diactl stop`
3. ลบ `~/.local/bin/diactl*`, `~/.config/diactl`, `~/.local/state/diactl`, `~/.agents/skills/diactl`, `~/.claude/skills/diactl`, โฟลเดอร์ `diactl-extension` ในโฟลเดอร์ผู้ใช้ (ถ้าใช้ WSL คือโฟลเดอร์ผู้ใช้ฝั่ง Windows) และโฟลเดอร์ที่ clone มา

## License

[MIT](LICENSE)
