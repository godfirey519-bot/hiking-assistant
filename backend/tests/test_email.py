"""邮件服务测试：配置校验 / 邮件内容构建 / SMTP 发送（mock smtplib）"""
import pytest

from app.services import email_service


def test_reset_email_content():
    msg = email_service._build_reset_email("user@example.com", "abc123token")
    assert "密码重置" in str(msg["Subject"])
    # 正文是 base64/utf-8 编码，解码后应包含重置链接与 token
    import base64
    body = msg.get_payload(decode=True).decode("utf-8")
    assert "http://localhost:5173/reset-password?token=abc123token" in body
    assert "30 分钟" in body


def test_send_requires_smtp_config(monkeypatch):
    """SMTP 未配置 → 明确抛 EmailNotConfiguredError（不静默假装已发送）"""
    from app.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "")
    with pytest.raises(email_service.EmailNotConfiguredError):
        email_service.send_reset_email("user@example.com", "token")


def test_send_requires_sender(monkeypatch):
    from app.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_user", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    with pytest.raises(email_service.EmailNotConfiguredError):
        email_service.send_reset_email("user@example.com", "token")


class _FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port
        self.started_tls = False
        self.logged_in = None
        self.sent = None
        _FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        self.started_tls = True

    def login(self, user, password):
        self.logged_in = (user, password)

    def sendmail(self, sender, to, msg):
        self.sent = (sender, to, msg)


def test_send_starttls_path(monkeypatch):
    """STARTTLS 模式（587）：走 SMTP + starttls + login + sendmail"""
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(s, "smtp_port", 587)
    monkeypatch.setattr(s, "smtp_user", "sender@example.com")
    monkeypatch.setattr(s, "smtp_password", "pw")
    monkeypatch.setattr(s, "smtp_from", "sender@example.com")
    monkeypatch.setattr(s, "smtp_use_tls", True)
    _FakeSMTP.instances.clear()
    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeSMTP)

    email_service.send_reset_email("dest@example.com", "tok")
    inst = _FakeSMTP.instances[0]
    assert inst.started_tls is True
    assert inst.logged_in == ("sender@example.com", "pw")
    assert inst.sent[1] == ["dest@example.com"]


def test_send_ssl_path(monkeypatch):
    """SSL 直连模式（465）：走 SMTP_SSL，不调 starttls"""
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(s, "smtp_port", 465)
    monkeypatch.setattr(s, "smtp_user", "sender@example.com")
    monkeypatch.setattr(s, "smtp_password", "pw")
    monkeypatch.setattr(s, "smtp_from", "sender@example.com")
    monkeypatch.setattr(s, "smtp_use_tls", False)
    _FakeSMTP.instances.clear()
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", _FakeSMTP)

    email_service.send_reset_email("dest@example.com", "tok")
    inst = _FakeSMTP.instances[0]
    assert inst.started_tls is False
    assert inst.sent[1] == ["dest@example.com"]


def test_send_failure_raises(monkeypatch):
    """SMTP 发送异常 → 包装为 EmailSendError"""
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(s, "smtp_user", "sender@example.com")
    monkeypatch.setattr(s, "smtp_from", "sender@example.com")

    class Broken:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            raise OSError("connection refused")

    monkeypatch.setattr(email_service.smtplib, "SMTP", Broken)
    with pytest.raises(email_service.EmailSendError):
        email_service.send_reset_email("dest@example.com", "tok")
