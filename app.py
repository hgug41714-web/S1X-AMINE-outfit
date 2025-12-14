from flask import Flask, request, jsonify, send_file
from PIL import Image
from io import BytesIO
import os
import httpx
import json
import base64
from Crypto.Cipher import AES
from google.protobuf import json_format

# استيراد ملفات protobuf
try:
    import FreeFire_pb2
    import main_pb2
    import AccountPersonalShow_pb2
except ImportError as e:
    print(f"Protobuf import error: {e}")
    # إنشاء كائنات وهمية للطوارئ
    class DummyProto:
        def __init__(self): pass
        def ParseFromString(self, x): pass
        def SerializeToString(self): return b""
    
    FreeFire_pb2 = type('FreeFire_pb2', (), {'LoginReq': DummyProto, 'LoginRes': DummyProto})()
    main_pb2 = type('main_pb2', (), {'GetPlayerPersonalShow': DummyProto})()
    AccountPersonalShow_pb2 = type('AccountPersonalShow_pb2', (), {'AccountPersonalShowInfo': DummyProto})()

app = Flask(__name__)

# التهيئة
try:
    MAIN_KEY = base64.b64decode('WWcmdGMlREV1aDYlWmNeOA==')
    MAIN_IV = base64.b64decode('Nm95WkRyMjJFM3ljaGpNJQ==')
except:
    MAIN_KEY = b'\x59\x69\x2c\x74\x63\x21\x44\x45\x75\x68\x36\x25\x5a\x63\x5e\x38'
    MAIN_IV = b'\x36\x6f\x79\x5a\x44\x72\x32\x32\x45\x33\x79\x63\x68\x6a\x4d\x25'

RELEASEVERSION = "OB51"
USERAGENT = "Dalvik/2.1.0 (Linux; U; Android 13; CPH2095 Build/RKQ1.211119.001)"
SUPPORTED_REGIONS = {"IND", "BR", "US", "SAC", "NA", "SG", "RU", "ID", "TW", "VN", "TH", "ME", "PK", "CIS", "BD", "EUROPE"}
MAIN_API_KEY = "S1X-TEAM"

def pad(text: bytes) -> bytes:
    padding_length = AES.block_size - (len(text) % AES.block_size)
    return text + bytes([padding_length] * padding_length)

def aes_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    try:
        aes = AES.new(key, AES.MODE_CBC, iv)
        return aes.encrypt(pad(plaintext))
    except Exception as e:
        print(f"Encryption error: {e}")
        return plaintext

def json_to_proto_sync(json_data: str, proto_message):
    try:
        json_format.ParseDict(json.loads(json_data), proto_message)
        return proto_message.SerializeToString()
    except Exception as e:
        print(f"Proto conversion error: {e}")
        return json_data.encode()

def decode_protobuf(encoded_data: bytes, message_type):
    try:
        instance = message_type()
        instance.ParseFromString(encoded_data)
        return json.loads(json_format.MessageToJson(instance))
    except Exception as e:
        print(f"Proto decode error: {e}")
        return {"error": "Failed to decode protobuf"}

def get_account_credentials(region: str) -> str:
    r = region.upper()
    if r == "IND":
        return "uid=3959796107&password=642AECAE83EA5A3578B4FD40FF56FA281D33F0DAFE1A25B90A01595BE501E4D2"
    elif r in {"BR", "US", "SAC", "NA"}:
        return "uid=3978687748&password=9C22CD3ED0E9781167583B815F53EB36AB9C560098324EF8DCD514B61A4146D7"
    else:
        return "uid=4236070853&password=5F8C65D041652C8A728452BFC6115792DBFBB80D1D0BF70BF0FF72900DF78E78"

def generate_jwt_token_sync(region: str):
    try:
        account = get_account_credentials(region)
        print(f"[INFO] 🔑 Generating token for region {region}...")

        url = "https://ffmconnect.live.gop.garenanow.com/oauth/guest/token/grant"
        payload = (
            f"{account}&response_type=token&client_type=2"
            "&client_secret=2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
            "&client_id=100067"
        )
        headers = {
            'User-Agent': USERAGENT,
            'Connection': "Keep-Alive",
            'Accept-Encoding': "gzip",
            'Content-Type': "application/x-www-form-urlencoded"
        }

        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, data=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            token_val = data.get("access_token")
            open_id = data.get("open_id")

        body = json.dumps({
            "open_id": open_id,
            "open_id_type": "4",
            "login_token": token_val,
            "orign_platform_type": "4"
        })

        login_req = FreeFire_pb2.LoginReq()
        proto_bytes = json_to_proto_sync(body, login_req)
        payload_enc = aes_cbc_encrypt(MAIN_KEY, MAIN_IV, proto_bytes)

        url = "https://loginbp.ggblueshark.com/MajorLogin"
        headers = {
            'User-Agent': USERAGENT,
            'Connection': "Keep-Alive",
            'Accept-Encoding': "gzip",
            'Content-Type': "application/octet-stream",
            'Expect': "100-continue",
            'X-Unity-Version': "2018.4.11f1",
            'X-GA': "v1 1",
            'ReleaseVersion': RELEASEVERSION
        }

        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, data=payload_enc, headers=headers)
            resp.raise_for_status()
            login_res = decode_protobuf(resp.content, FreeFire_pb2.LoginRes)

        print(f"[INFO] ✅ Token generated successfully for region {region}")
        return {
            'token': f"Bearer {login_res.get('token', '')}",
            'region': login_res.get('lockRegion', ''),
            'server_url': login_res.get('serverUrl', '')
        }
    except Exception as e:
        print(f"[ERROR] Token generation failed: {e}")
        return {'token': '', 'region': '', 'server_url': ''}

def GetAccountInformation_sync(uid, unk, region, endpoint):
    try:
        region = region.upper()
        if region not in SUPPORTED_REGIONS:
            raise ValueError(f"Unsupported region: {region}")

        print(f"\n[INFO] 🔍 Fetching information for UID {uid} (Region: {region})...")

        token_info = generate_jwt_token_sync(region)
        token = token_info['token']
        server = token_info['server_url']
        
        if not token or not server:
            raise Exception("Failed to generate token or get server URL")

        payload = json_to_proto_sync(json.dumps({'a': uid, 'b': unk}), main_pb2.GetPlayerPersonalShow())
        data_enc = aes_cbc_encrypt(MAIN_KEY, MAIN_IV, payload)

        headers = {
            'User-Agent': USERAGENT,
            'Connection': "Keep-Alive",
            'Accept-Encoding': "gzip",
            'Content-Type': "application/octet-stream",
            'Expect': "100-continue",
            'Authorization': token,
            'X-Unity-Version': "2018.4.11f1",
            'X-GA': "v1 1",
            'ReleaseVersion': RELEASEVERSION
        }

        with httpx.Client(timeout=20.0) as client:
            resp = client.post(server + endpoint, data=data_enc, headers=headers)
            resp.raise_for_status()
            result = decode_protobuf(resp.content, AccountPersonalShow_pb2.AccountPersonalShowInfo)

        print(f"[INFO] ✅ Successfully fetched information for UID {uid}!")
        return result
    except Exception as e:
        print(f"[ERROR] Failed to get account info: {e}")
        return {"error": str(e)}

def fetch_and_process_image(image_url, size=None):
    try:
        response = httpx.get(image_url, timeout=10.0)
        if response.status_code == 200:
            image = Image.open(BytesIO(response.content)).convert("RGBA")
            if size:
                image = image.resize(size, Image.Resampling.LANCZOS)
            return image
    except Exception as e:
        print(f"[ERROR] Failed to fetch image {image_url}: {e}")
    return None

@app.route('/')
def home():
    return jsonify({
        "message": "FreeFire Outfit API is running!",
        "endpoint": "/out?uid=USER_ID&region=REGION&key=API_KEY",
        "supported_regions": list(SUPPORTED_REGIONS),
        "status": "active"
    })

@app.route('/health')
def health():
    return jsonify({"status": "healthy", "timestamp": os.environ.get('VERCEL_REGION', 'unknown')})

@app.route('/out', methods=['GET'])
def outfit_image():
    try:
        uid = request.args.get('uid')
        region = request.args.get('region')
        key = request.args.get('key')

        if not uid or not region:
            return jsonify({'error': 'Missing uid or region'}), 400
        if key != MAIN_API_KEY:
            return jsonify({'error': 'Invalid or missing API key'}), 403

        raw_data = GetAccountInformation_sync(uid, "7", region, "/GetPlayerPersonalShow")
        
        if "error" in raw_data:
            return jsonify({'error': 'Failed to fetch account data', 'details': raw_data['error']}), 500

        # استخراج البيانات مع قيم افتراضية آمنة
        clothes_ids = raw_data.get("profileInfo", {}).get("clothes", []) or []
        equipped_skills = raw_data.get("profileInfo", {}).get("equipedSkills", []) or []
        pet_info = raw_data.get("petInfo", {}) or {}
        pet_id = pet_info.get("id")
        basic_info = raw_data.get("basicInfo", {}) or {}
        weapon_ids = basic_info.get("weaponSkinShows", []) or []
        weapon_id = weapon_ids[0] if weapon_ids else None

        print(f"[DATA] Processing UID: {uid}")
        print(f"[DATA] Clothes: {len(clothes_ids)} items")
        print(f"[DATA] Skills: {len(equipped_skills)} skills")
        print(f"[DATA] Pet: {pet_id}")
        print(f"[DATA] Weapon: {weapon_id}")

        # إنشاء صورة الخلفية
        bg_url = 'https://iili.io/F0yOX6B.png'
        background_image = fetch_and_process_image(bg_url, size=(1024, 1024))
        if not background_image:
            return jsonify({'error': 'Failed to fetch background image'}), 500

        # معالجة الملابس
        required_starts = ["211", "214", "211", "203", "204", "205"]
        fallback_ids = ["211000000", "214000000", "208000000", "203000000", "204000000", "205000000"]
        used_ids = set()
        positions = [
            {'x': 135, 'y': 142}, {'x': 728, 'y': 170}, {'x': 820, 'y': 400},
            {'x': 40, 'y': 355}, {'x': 50, 'y': 575}, {'x': 174, 'y': 752}
        ]

        for idx, code in enumerate(required_starts):
            matched = None
            for oid in clothes_ids:
                str_oid = str(oid)
                if str_oid.startswith(code) and oid not in used_ids:
                    matched = oid
                    used_ids.add(oid)
                    break
            if matched is None:
                matched = fallback_ids[idx]
            
            url = f'https://raw.githubusercontent.com/I-SHOW-AKIRU200/All/main/icon/{matched}.png'
            img = fetch_and_process_image(url, size=(170, 170))
            if img:
                pos = positions[idx]
                background_image.paste(img, (pos['x'], pos['y']), img)

        # إضافة البطل
        avatar_id = next((s for s in equipped_skills if str(s).endswith("06")), 406)
        avatar_img = fetch_and_process_image(f'https://characteriroxmar.vercel.app/chars?id={avatar_id}', (650, 780))
        if avatar_img:
            center_x = (1024 - avatar_img.width) // 2
            background_image.paste(avatar_img, (center_x, 145), avatar_img)

        # إضافة الحيوان الأليف
        if pet_id:
            pet_img = fetch_and_process_image(f'https://dl.cdn.freefireofficial.com/icons/{pet_id}.png', (140, 140))
            if pet_img:
                background_image.paste(pet_img, (728, 740), pet_img)

        # إضافة السلاح
        if weapon_id:
            weapon_img = fetch_and_process_image(f'https://dl.cdn.freefireofficial.com/icons/{weapon_id}.png', (330, 200))
            if weapon_img:
                background_image.paste(weapon_img, (670, 564), weapon_img)

        # إرجاع الصورة
        img_io = BytesIO()
        background_image.save(img_io, 'PNG')
        img_io.seek(0)
        
        print(f"[SUCCESS] Image generated for UID {uid}")
        return send_file(img_io, mimetype='image/png')

    except Exception as e:
        print(f"[CRITICAL] Error in outfit_image: {e}")
        return jsonify({'error': 'Internal server error', 'details': str(e)}), 500

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port, debug=False)
