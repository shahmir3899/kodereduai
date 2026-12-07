"""The Latin font shipped for Word drawings (paper_blocks/fonts): the same letters on Render as on a Windows PC."""
import pytest

from examinations.paper_blocks.scene import _FONT_FILES, _font
from examinations.paper_blocks.urdu import FONT_DIR

PRINTED = ''.join(chr(c) for c in range(32, 127)) + '×÷−–—°·±≤≥≠½¼¾√π£“”‘’…éñ'


@pytest.mark.parametrize('bold', [False, True])
class TestLatinFont:
    def test_drawings_use_the_shipped_file(self, bold):
        assert _font(18, bold).path == str(FONT_DIR / _FONT_FILES[bold])
        assert _font(18, bold).getname() == ('Fira Sans', 'Bold' if bold else 'Regular')

    def test_the_file_is_whole_and_holds_every_sign_we_print(self, bold):
        # fontTools is on the developer's machine, not a server requirement.
        TTFont = pytest.importorskip('fontTools.ttLib').TTFont
        font = TTFont(FONT_DIR / _FONT_FILES[bold], checkChecksums=2)  # 2: a damaged file raises
        for table in font.keys():
            font[table]
        missing = [c for c in PRINTED if ord(c) not in font.getBestCmap()]
        assert not missing, missing


def test_the_licence_ships_with_the_font():
    assert 'SIL Open Font License' in (FONT_DIR / 'OFL-FiraSans.txt').read_text(encoding='utf-8')
