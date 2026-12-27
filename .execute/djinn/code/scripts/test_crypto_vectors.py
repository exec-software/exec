# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
"""Offline known-answer tests of the exact primitives imported by the notes provider.

All values below are public standards examples. Use test_notes.py for Djinn's
actual parameters, container layout, file handling and authentication failures.
"""

from pathlib import Path
import runpy
import unittest

provider = runpy.run_path(str(Path(__file__).with_name("notes.py")))
hexbytes = bytes.fromhex


class PublishedExamples(unittest.TestCase):
    def test_scrypt_rfc7914_section_12(self):
        kdf = provider["Scrypt"](salt=b"", length=64, n=16, r=1, p=1)
        self.assertEqual(kdf.derive(b""), hexbytes(
            "77d6576238657b203b19ca42c18a0497 f16b4844e3074ae8dfdffa3fede21442"
            "fcd0069ded0948f8326a753a0fc81f17 e8d3e0fb2e0d3628cf35e20c38d18906"
        ))

    def test_x25519_rfc7748_section_5_2(self):
        start = bytes([9]) + bytes(31)
        k = provider["X25519PrivateKey"].from_private_bytes(start)
        u = provider["X25519PublicKey"].from_public_bytes(start)
        self.assertEqual(k.exchange(u), hexbytes(
            "422c8e7a6227d7bca1350b3e2bb7279f 7897b87bb6854b783c60e80311ae3079"
        ))

    def test_hkdf_sha256_rfc5869_appendix_a_1(self):
        kdf = provider["HKDF"](provider["hashes"].SHA256(), 42, bytes(range(13)),
                               bytes(range(240, 250)))
        self.assertEqual(kdf.derive(bytes([11]) * 22), hexbytes(
            "3cb25f25faacd57a90434f64d0362f2a 2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
            "34007208d5b887185865"
        ))

    def check_aead(self, cipher, nonce, aad, message, reference):
        self.assertEqual(cipher.encrypt(nonce, message, aad), reference)
        self.assertEqual(cipher.decrypt(nonce, reference, aad), message)

    def test_chacha20_poly1305_rfc8439_section_2_8_2(self):
        self.check_aead(
            provider["ChaCha20Poly1305"](bytes(range(128, 160))),
            hexbytes("07000000 4041424344454647"), hexbytes("50515253 c0c1c2c3c4c5c6c7"),
            b"Ladies and Gentlemen of the class of '99: If I could offer you only one "
            b"tip for the future, sunscreen would be it.",
            hexbytes(
                "d31a8d34648e60db7b86afbc53ef7ec2 a4aded51296e08fea9e2b5a736ee62d6"
                "3dbea45e8ca9671282fafb69da92728b 1a71de0a9e060b2905d6a5b67ecd3b36"
                "92ddbd7f2d778b8c9803aee328091b58 fab324e4fad675945585808b4831d7bc"
                "3ff4def08e4b7a9de576d26586cec64b 6116 1ae10b594f09e26a7e902ecbd0600691"
            ),
        )

    def test_aes256_gcm_nist_gcm_example_2(self):
        # NIST CSRC AES_GCM.pdf, GCM-AES256 example 2, pp. 22–23.
        self.check_aead(
            provider["AESGCM"](hexbytes("feffe992 8665731c 6d6a8f94 67308308") * 2),
            hexbytes("cafebabe facedbad decaf888"),
            b"", hexbytes(
                "d9313225 f88406e5 a55909c5 aff5269a 86a7a953 1534f7da 2e4c303d 8a318a72"
                "1c3c0c95 95680953 2fcf0e24 49a6b525 b16aedf5 aa0de657 ba637b39 1aafd255"
            ),
            hexbytes(
                "522dc1f0 99567d07 f47f37a3 2a84427d 643a8cdc bfe5c0c9 7598a2bd 2555d1aa"
                "8cb08e48 590dbb3d a7b08b10 56828838 c5f61e63 93ba7a0a bcc9f662 898015ad"
                "b094dac5 d93471bd ec1a5022 70e3cc6c"
            ),
        )


if __name__ == "__main__":
    unittest.main()
