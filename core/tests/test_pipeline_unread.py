"""The pictures a recogniser profile leaves unread."""

import httpx
import pytest

from pipeline_support import (
    StandInLayout,
    completion,
    pipeline_config,
    small_pdf,
)
from slm_ocr.pipeline.layout import LabelMapping, LayoutConfig, Region
from slm_ocr.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import RecognitionConfig, RecognitionKind
from slm_ocr.result import ElementStatus, ElementType

pytestmark = pytest.mark.anyio

PICTURES = ["chart", "footer_image", "header_image", "image", "seal"]


def regions(*labels: str) -> dict[int, list[Region]]:
    return {
        1: [
            Region(
                label=label,
                box=(0, 20 * order, 100, 20 * order + 20),
                score=0.9,
                order=order,
            )
            for order, label in enumerate(labels)
        ]
    }


async def parse(
    labels: list[str],
    *,
    profile: str = "paddleocr-vl-1.8",
    layout: LayoutConfig | None = None,
) -> ParseOutcome:
    def engine(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=completion("read"))

    async with Pipeline(
        pipeline_config(recognition=RecognitionConfig(profile=profile), layout=layout),
        layout=StandInLayout(regions(*labels)),
        transport=httpx.MockTransport(engine),
    ) as pipeline:
        return await pipeline.parse(small_pdf(["a page"]))


def texts(parsed: ParseOutcome) -> list[str | None]:
    assert parsed.result is not None
    assert all(
        element.status is ElementStatus.SUCCEEDED for element in parsed.result.elements
    )
    return [element.text for element in parsed.result.elements]


async def test_a_picture_beside_text_is_not_sent_and_has_no_text() -> None:
    parsed = await parse(["text", *PICTURES])

    assert texts(parsed) == ["read", "", "", "", "", ""]
    assert parsed.outcome is Outcome.SUCCEEDED
    assert (parsed.report.regions, parsed.report.recognition_requests) == (6, 1)


@pytest.mark.parametrize("labels", [["image"], ["image", "seal", "chart"]])
async def test_a_page_of_nothing_but_pictures_is_read_whole(
    labels: list[str],
) -> None:
    parsed = await parse(labels)

    assert texts(parsed) == ["read"] * len(labels)
    assert parsed.report.recognition_requests == len(labels)


async def test_a_picture_is_read_where_no_other_region_is_to_be_read() -> None:
    layout = LayoutConfig(
        label_mappings={
            "number": LabelMapping(element_type=ElementType.PAGE_NUMBER, kind=None)
        }
    )

    parsed = await parse(["image", "number"], layout=layout)

    assert texts(parsed) == ["read", ""]


async def test_a_label_the_caller_maps_otherwise_is_read_as_it_says() -> None:
    layout = LayoutConfig(
        label_mappings={
            "seal": LabelMapping(
                element_type=ElementType.OTHER, kind=RecognitionKind.TEXT
            )
        }
    )

    parsed = await parse(["text", "seal", "image"], layout=layout)

    assert texts(parsed) == ["read", "read", ""]


@pytest.mark.parametrize("profile", ["glm-ocr", "qwen3.5-4b"])
async def test_the_other_recognisers_are_sent_the_pictures(profile: str) -> None:
    parsed = await parse(["text", *PICTURES], profile=profile)

    assert texts(parsed) == ["read"] * 6
