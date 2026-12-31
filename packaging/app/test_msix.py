"""Tests for packaging/app/msix/: Store MSIX manifest, assets, and build_msix.ps1."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image

DAY = Path(__file__).resolve().parent
GOC = DAY.parents[1]
MSIX = DAY / "msix"
ASSETS = MSIX / "Assets"
MANIFEST = MSIX / "AppxManifest.xml"
SCRIPT = MSIX / "build_msix.ps1"

NS = {
    "appx": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "uap5": "http://schemas.microsoft.com/appx/manifest/uap/windows10/5",
    "uap10": "http://schemas.microsoft.com/appx/manifest/uap/windows10/10",
    "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
}


def _api_desktop_version() -> str:
    src = (GOC / "backend" / "app" / "api_desktop.py").read_text(encoding="utf-8")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', src, re.M)
    assert m, "VERSION not found in api_desktop.py"
    return m.group(1)


def _corners_transparent(img: Image.Image) -> bool:
    w, h = img.size
    return all(img.getpixel((x, y))[3] == 0 for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)))


def test_appx_manifest_values_and_namespaces():
    raw = MANIFEST.read_text(encoding="utf-8")
    assert "FocusDesk - Study &amp; Flashcards" in raw
    root = ET.fromstring(raw)

    ignorable = set(root.attrib.get("IgnorableNamespaces", "").split())
    assert {"uap", "uap5", "uap10", "rescap"} <= ignorable

    identity = root.find("appx:Identity", NS)
    assert identity is not None
    assert identity.attrib["Name"] == "ToiLaConCa.FocusDesk-StudyFlashcards"
    assert identity.attrib["Publisher"] == "CN=13E415A4-71EE-46A8-9C46-0C8E1455ECA6"
    assert identity.attrib["Version"] == "1.0.0.0"
    assert identity.attrib["Version"] == _api_desktop_version() + ".0"
    assert identity.attrib["ProcessorArchitecture"] == "x64"

    props = root.find("appx:Properties", NS)
    assert props is not None
    assert props.findtext("appx:DisplayName", namespaces=NS) == "FocusDesk - Study & Flashcards"
    assert props.findtext("appx:PublisherDisplayName", namespaces=NS) == "ToiLaConCa"
    assert props.findtext("appx:Logo", namespaces=NS) == r"Assets\StoreLogo.png"

    resources = root.findall("appx:Resources/appx:Resource", NS)
    assert [r.attrib.get("Language") for r in resources] == ["vi-VN"]

    tdf = root.findall("appx:Dependencies/appx:TargetDeviceFamily", NS)
    assert len(tdf) == 1
    assert tdf[0].attrib["Name"] == "Windows.Desktop"
    assert tdf[0].attrib["MinVersion"] == "10.0.19041.0"
    assert tdf[0].attrib["MaxVersionTested"] == "10.0.26100.0"

    caps = list(root.find("appx:Capabilities", NS))
    assert len(caps) == 1
    assert caps[0].tag == f"{{{NS['rescap']}}}Capability"
    assert caps[0].attrib["Name"] == "runFullTrust"

    app = root.find("appx:Applications/appx:Application", NS)
    assert app is not None
    assert app.attrib["Id"] == "FocusDesk"
    assert app.attrib["Executable"] == "FocusDesk.exe"
    assert app.attrib[f"{{{NS['uap10']}}}RuntimeBehavior"] == "packagedClassicApp"
    assert app.attrib[f"{{{NS['uap10']}}}TrustLevel"] == "mediumIL"

    vis = app.find("uap:VisualElements", NS)
    assert vis is not None
    assert vis.attrib["DisplayName"] == "FocusDesk - Study & Flashcards"
    assert vis.attrib["BackgroundColor"] == "transparent"
    assert vis.attrib["Square150x150Logo"] == r"Assets\Square150x150Logo.png"
    assert vis.attrib["Square44x44Logo"] == r"Assets\Square44x44Logo.png"

    alias = app.find("appx:Extensions/uap5:Extension/uap5:AppExecutionAlias/uap5:ExecutionAlias", NS)
    assert alias is not None
    ext = app.find("appx:Extensions/uap5:Extension", NS)
    assert ext is not None and ext.attrib["Category"] == "windows.appExecutionAlias"
    assert alias.attrib["Alias"] == "focusdesk.exe"


def test_every_asset_named_in_manifest_exists():
    root = ET.fromstring(MANIFEST.read_text(encoding="utf-8"))
    logo = root.findtext("appx:Properties/appx:Logo", namespaces=NS)
    vis = root.find("appx:Applications/appx:Application/uap:VisualElements", NS)
    paths = [logo, vis.attrib["Square150x150Logo"], vis.attrib["Square44x44Logo"]]
    for rel in paths:
        assert rel and (MSIX / rel.replace("\\", "/")).is_file(), rel


@pytest.mark.parametrize("name,size", [
    ("StoreLogo.png", 50),
    ("Square44x44Logo.png", 44),
    ("Square150x150Logo.png", 150),
    ("Square44x44Logo.targetsize-16_altform-unplated.png", 16),
    ("Square44x44Logo.targetsize-24_altform-unplated.png", 24),
    ("Square44x44Logo.targetsize-32_altform-unplated.png", 32),
    ("Square44x44Logo.targetsize-48_altform-unplated.png", 48),
    ("Square44x44Logo.targetsize-256_altform-unplated.png", 256),
])
def test_assets_exact_size_rgba_and_transparent_corners(name, size):
    path = ASSETS / name
    assert path.is_file(), path
    with Image.open(path) as img:
        assert img.size == (size, size)
        assert img.mode == "RGBA"
        assert _corners_transparent(img), f"{name} corners must be transparent"


def test_unplated_assets_match_present_pngs():
    for size in (16, 24, 32, 48, 256):
        src = DAY / "icon" / f"focusdesk-{size}.png"
        dst = ASSETS / f"Square44x44Logo.targetsize-{size}_altform-unplated.png"
        assert dst.read_bytes() == src.read_bytes()


def test_square150_has_two_thirds_picture_and_transparent_rim():
    with Image.open(ASSETS / "Square150x150Logo.png") as img:
        bbox = img.getbbox()
        assert bbox is not None
        left, top, right, bottom = bbox
        width = right - left
        height = bottom - top
        assert 90 <= width <= 110 and 90 <= height <= 110
        assert left >= 20 and top >= 20 and (150 - right) >= 20 and (150 - bottom) >= 20


def test_build_msix_ps1_is_ascii_has_no_secret_and_covers_requirements():
    raw = SCRIPT.read_bytes()
    text = raw.decode("ascii")

    # No password or key file references
    lower = text.lower()
    for forbidden in ("password", ".pfx", ".pvk", ".key", ".pem", ".p12", "export-pfxcertificate", "convertto-securestring"):
        assert forbidden not in lower, f"forbidden token {forbidden!r} in build_msix.ps1"
    assert not re.search(r"(?:^|\s)/p(?:\s|$)", lower), "signtool /p password switch must not be used"

    assert '$ErrorActionPreference = "Stop"' in text
    assert "$LASTEXITCODE -ne 0" in text
    assert "makepri.exe" in lower and "makeappx.exe" in lower and "signtool.exe" in lower
    assert "MicrosoftEdgeWebview2Setup.exe" in text
    assert "Cert:\\CurrentUser\\My" in text
    assert "AddDays(2)" in text
    assert "-DeleteKey" in text
    assert "Export-Certificate" in text
    assert "[switch]$Test" in text


def test_huong_dan_documents_msix():
    doc = (DAY / "HUONG_DAN.md").read_text(encoding="utf-8")
    assert "MSIX" in doc and "build_msix.ps1" in doc


def test_the_program_says_it_is_dpi_aware():
    root = ET.fromstring((DAY / "focusdesk.manifest").read_text(encoding="utf-8").split("?>", 1)[1])
    said = {e.tag.split("}")[1]: e.text for e in root.iter() if e.text and e.text.strip()}
    assert said == {"dpiAware": "true/pm", "dpiAwareness": "PerMonitorV2", "longPathAware": "true"}
    assert '"focusdesk.manifest"' in (DAY / "focusdesk.spec").read_text(encoding="utf-8")
