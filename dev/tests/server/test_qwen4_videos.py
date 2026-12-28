"""Qwen4's video format, timestamps and placeholder expansion, server-side.

The sandboxed VideoToolbox decoding that Qwen4 shares with Muse Glimmer is
tested in test_muse_glimmer_videos.py; what is tested here is what Qwen4
itself adds: its format, its groups' averaged timestamps, and the per-group
expansion its processor performs inside the template's one video pad.
"""

import unittest

from install.families import named
from server import videos
from server.chat_format import MUSE_GLIMMER, QWEN, QWEN4
from server.connections import HttpAdmission
from server.frontend import Frontend


class FakeTokenizer:
    """Maps the specials of Qwen4's and Muse's videos to ids; text stays text."""

    SPECIALS = {
        "<|video_pad|>": 248057,
        "<|vision_start|>": 248053,
        "<|vision_end|>": 248054,
        "<|video|>": 300,
        "<|vid_start|>": 301,
        "<|vid_frame_separator|>": 302,
        "<|vid_end|>": 303,
    }

    def convert_tokens_to_ids(self, token):
        return self.SPECIALS[token]


class Expander:
    """The pieces Frontend._video_tokens reads, for one chat format."""

    tokenizer = FakeTokenizer()
    _video_tokens = Frontend._video_tokens

    def __init__(self, chat_format):
        self.chat_format = chat_format

    def _tokenize(self, text, *, add_special_tokens=False):
        return text.split()


class FakeGroup:
    def __init__(self, tokens):
        # The token count a group's pads fill, as PreparedImage.tokens.
        self.tokens = tokens


class FakeVideo:
    def __init__(self, group_sizes, timestamps):
        self.groups = [FakeGroup(size) for size in group_sizes]
        self.timestamps = timestamps


class Qwen4VideoFormatTest(unittest.TestCase):
    def test_its_format_is_what_the_processor_takes(self):
        self.assertEqual(
            videos.QWEN4_VIDEO,
            videos.VideoFormat(
                fps=2.0,
                max_frames=600,
                frame_tokens=1024,
                patch=16,
                pool=1,
                temporal=2,
                average_timestamps=True,
            ),
        )
        # A token is a 32 x 32 pixel cell: 16-pixel patches merged 2 x 2, pooled
        # no further, so a video's group holds an image's own grid of tokens.
        self.assertEqual(videos.QWEN4_VIDEO.cell, 32)

    def test_the_image_cap_leaves_its_frame_tokens(self):
        # 4,194,304 pixels are 4096 cells a frame; Qwen4's own cap of 1024 stays.
        self.assertEqual(videos.QWEN4_VIDEO.within(4_194_304).frame_tokens, 1024)

    def test_its_chat_format_wraps_each_group_as_the_processor_writes(self):
        self.assertEqual(
            (
                QWEN4.video_pad,
                QWEN4.video_open,
                QWEN4.video_separator,
                QWEN4.video_close,
                QWEN4.video_timestamp.format(timestamp=12.25),
                QWEN4.video_group_open,
                QWEN4.video_group_close,
            ),
            (
                "<|video_pad|>",
                "",
                "",
                "",
                "<12.2 seconds>",
                "<|vision_start|>",
                "<|vision_end|>",
            ),
        )
        # The other Qwen families take no video.
        self.assertIsNone(QWEN.video_pad)

    def test_the_family_serves_video_and_its_format(self):
        family = named("Qwen4-35B-A3B")
        self.assertIs(family.video_format, videos.QWEN4_VIDEO)
        self.assertIs(family.chat_format, QWEN4)


class Qwen4SamplingTest(unittest.TestCase):
    def test_two_frames_a_second_in_whole_groups(self):
        indices = videos.sample_indices(900, 30.0, videos.QWEN4_VIDEO)
        self.assertEqual(len(indices), 60)
        self.assertEqual((indices[0], indices[-1]), (0, 899))
        self.assertEqual(len(indices) % 2, 0)
        self.assertEqual(indices, sorted(indices))
        # Two frames a second of the video, at most 600 of them.
        self.assertEqual(
            len(videos.sample_indices(10**6, 30.0, videos.QWEN4_VIDEO)), 600
        )


class Qwen4TimestampTest(unittest.TestCase):
    def setUp(self):
        self.frame_bytes = HttpAdmission(videos.MAX_VIDEO_FRAME_BYTES)

    def test_a_group_is_timestamped_by_its_frames_mean(self):
        preparation = videos._Preparation(videos.QWEN4_VIDEO, self.frame_bytes)
        indices = preparation.choose(900, 30.0)
        self.assertEqual(
            preparation.timestamps,
            tuple(
                (indices[i] + indices[i + 1]) / 2 / 30.0
                for i in range(0, len(indices), 2)
            ),
        )
        # The mean differs from the group's first frame, which is what Muse takes.
        first_frames = tuple(indices[i] / 30.0 for i in range(0, len(indices), 2))
        self.assertNotEqual(preparation.timestamps, first_frames)

    def test_muse_still_timestamps_a_group_by_its_first_frame(self):
        preparation = videos._Preparation(videos.MUSE_VIDEO, self.frame_bytes)
        indices = preparation.choose(900, 30.0)
        self.assertEqual(
            preparation.timestamps,
            tuple(indices[i] / 30.0 for i in range(0, len(indices), 2)),
        )


class Qwen4ExpansionTest(unittest.TestCase):
    def test_the_pad_expands_to_one_self_carried_chunk_per_group(self):
        video = FakeVideo([7, 3], [0.0, 1.0])
        tokens, starts = Expander(QWEN4)._video_tokens(video)
        pad, start, end = (
            FakeTokenizer.SPECIALS["<|video_pad|>"],
            FakeTokenizer.SPECIALS["<|vision_start|>"],
            FakeTokenizer.SPECIALS["<|vision_end|>"],
        )
        # The template's outer <|vision_start|>/<|vision_end|> stand around the
        # expansion; inside, every group carries its own timestamp and delimiters,
        # and no separator stands between groups.
        self.assertEqual(
            tokens,
            [
                "<0.0",
                "seconds>",
                start,
                *([pad] * 7),
                end,
                "<1.0",
                "seconds>",
                start,
                *([pad] * 3),
                end,
            ],
        )
        # Each group's tokens begin where its pads begin.
        self.assertEqual(starts, [3, 14])

    def test_muse_s_expansion_is_unchanged(self):
        video = FakeVideo([7, 3], [0.0, 1.0])
        tokens, starts = Expander(MUSE_GLIMMER)._video_tokens(video)
        pad, start, end, separator = (
            FakeTokenizer.SPECIALS["<|video|>"],
            FakeTokenizer.SPECIALS["<|vid_start|>"],
            FakeTokenizer.SPECIALS["<|vid_end|>"],
            FakeTokenizer.SPECIALS["<|vid_frame_separator|>"],
        )
        self.assertEqual(
            tokens,
            [
                start,
                "Time:",
                "0.0s",
                *([pad] * 7),
                separator,
                "Time:",
                "1.0s",
                *([pad] * 3),
                end,
            ],
        )
        self.assertEqual(starts, [3, 13])


if __name__ == "__main__":
    unittest.main()
