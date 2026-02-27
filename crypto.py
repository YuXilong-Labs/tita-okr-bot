from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import base64

KEY_SRC = "38fhaBCFyIOG7zgXp7K4AoFGuB9fPbOeX4mzhUhgKl3"

def encrypt(text: str) -> str:
    # 取前 32 字节作为 key（AES-256）
    key = KEY_SRC[:32].encode("utf-8")

    # ECB 模式
    cipher = AES.new(key, AES.MODE_ECB)

    # PKCS7 padding
    padded_data = pad(text.encode("utf-8"), AES.block_size)

    # 加密
    encrypted = cipher.encrypt(padded_data)

    # Base64 输出
    return base64.b64encode(encrypted).decode("utf-8")


def decrypt(ciphertext_base64: str) -> str:
    key = KEY_SRC[:32].encode("utf-8")
    cipher = AES.new(key, AES.MODE_ECB)

    encrypted_bytes = base64.b64decode(ciphertext_base64)
    decrypted = cipher.decrypt(encrypted_bytes)

    return unpad(decrypted, AES.block_size).decode("utf-8")

if __name__ == "__main__":
    # 测试
    print(encrypt("15890949305"))
    print(encrypt("abcd1234"))

    print(decrypt("YwV21IbAYbC3uQ9C/AleMw=="))
    print(decrypt("0+jRh7vIw+DBQNEBYaCBtA=="))
