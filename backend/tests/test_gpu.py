"""
Tests for your own rented GPU (gpu.py) and the H3 provider (providers/comfy_h3.py),
against a fake Runpod API and a fake ComfyUI (httpx.MockTransport).
No network, no API key, no money spent.
"""

import json

import httpx
import pytest

from app.gpu import CHECK_COMMAND, DOWNLOAD_BYTES, GpuManager, RunpodApi, RunpodError
from app.providers import GenerationOptions, ProviderEntry, ProviderError
from app.providers import comfy_h3
from app.providers.comfy_h3 import H3Provider, build_workflow, canvas_size, frame_count, write_prompt


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class FakeRunpod:
    """Answers like Runpod's REST API v2 for one pod."""

    def __init__(self, balance: float = 12.5) -> None:
        self.balance = balance
        self.pod_status = "CREATED"
        self.exec_status = 200
        self.exec_stdout = "started|0|000\n"
        self.created: dict | None = None
        self.deleted = False
        self.exec_commands: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v2/billing/balance":
            return httpx.Response(200, json={"balanceAmount": self.balance, "billingMode": "PREPAID"})
        if request.method == "POST" and path == "/v2/pods":
            self.created = json.loads(request.content)
            return httpx.Response(201, json={"id": "pod1", "cost": 2.69, "dataCenterId": "EUR-IS-1"})
        if path == "/v2/pods/pod1":
            if request.method == "DELETE":
                self.deleted = True
                return httpx.Response(204)
            if self.deleted:
                return httpx.Response(404, json={"detail": "not found"})
            return httpx.Response(200, json={"id": "pod1", "status": self.pod_status, "cost": 2.69})
        if path == "/v2/pods/pod1/exec":
            self.exec_commands.append(json.loads(request.content)["command"][2])
            if self.exec_status != 200:
                return httpx.Response(self.exec_status, json={"detail": "Pod container is starting"})
            return httpx.Response(200, json={"stdout": self.exec_stdout, "stderr": "", "exitCode": 0})
        return httpx.Response(404)


@pytest.fixture
def runpod():
    return FakeRunpod()


@pytest.fixture
def clock():
    return FakeClock()


def make_manager(fake: FakeRunpod, clock: FakeClock, tmp_path) -> GpuManager:
    return GpuManager(
        api=RunpodApi("test-key", transport=httpx.MockTransport(fake)),
        state_path=tmp_path / "gpu.json",
        gpu_type="NVIDIA RTX PRO 6000 Blackwell Server Edition",
        data_centers=["EUR-IS-1", "CA-MTL-3"],
        idle_minutes=15,
        max_hours=3,
        clock=clock,
    )


def ready_manager(fake: FakeRunpod, clock: FakeClock, tmp_path) -> GpuManager:
    gpu = make_manager(fake, clock, tmp_path)
    gpu.start()
    fake.pod_status = "RUNNING"
    fake.exec_stdout = "ready|123|200\n"
    gpu.tick()
    assert gpu.status()["state"] == "ready"
    return gpu


# ----- the GPU manager ---------------------------------------------------------


def test_start_rents_the_pod_safely(runpod, clock, tmp_path):
    gpu = make_manager(runpod, clock, tmp_path)
    status = gpu.start()

    body = runpod.created
    assert body["templateId"] == "g6myiqh683"
    assert body["dataCenterIds"] == ["EUR-IS-1", "CA-MTL-3"]  # only where H3's licence allows
    assert body["gpu"]["id"] == "NVIDIA RTX PRO 6000 Blackwell Server Edition"
    assert body["ports"] == ["8188/http"]  # only ComfyUI is reachable from outside
    assert len(body["env"]["COMFYUI_PASSWORD"]) >= 12  # the template wants 12+ characters
    assert body["stopAt"].endswith("Z")  # the safety net for when the backend is off
    assert status["state"] == "starting"
    assert status["cost_per_hour"] == 2.69
    assert status["balance_usd"] == 12.5
    # Saved, so a backend restart can't forget a pod that's costing money.
    assert json.loads((tmp_path / "gpu.json").read_text())["pod_id"] == "pod1"


def test_start_twice_rents_one_pod(runpod, clock, tmp_path):
    gpu = make_manager(runpod, clock, tmp_path)
    gpu.start()
    runpod.created = None
    gpu.start()
    assert runpod.created is None


def test_start_refuses_with_almost_no_credit(clock, tmp_path):
    fake = FakeRunpod(balance=0.4)
    gpu = make_manager(fake, clock, tmp_path)
    with pytest.raises(RunpodError, match="balance"):
        gpu.start()
    assert fake.created is None


def test_setup_moves_from_booting_to_downloading_to_ready(runpod, clock, tmp_path):
    gpu = make_manager(runpod, clock, tmp_path)
    gpu.start()

    gpu.tick()  # the pod isn't running yet
    assert gpu.status()["state"] == "starting"

    runpod.pod_status = "RUNNING"
    runpod.exec_status = 409  # container still starting
    gpu.tick()
    assert gpu.status()["state"] == "starting"

    runpod.exec_status = 200
    runpod.exec_stdout = f"downloading|{DOWNLOAD_BYTES // 2}|000\n"
    gpu.tick()
    status = gpu.status()
    assert (status["state"], status["progress"]) == ("setting_up", 50)
    assert runpod.exec_commands[-1] == CHECK_COMMAND  # the same command starts and checks the setup
    with pytest.raises(ProviderError, match="getting ready"):
        gpu.target()

    runpod.exec_stdout = "ready|123|200\n"
    gpu.tick()
    assert gpu.status()["state"] == "ready"
    target = gpu.target()
    assert target.url == "https://pod1-8188.proxy.runpod.net"
    assert target.password == runpod.created["env"]["COMFYUI_PASSWORD"]


def test_failed_setup_deletes_the_pod(runpod, clock, tmp_path):
    gpu = make_manager(runpod, clock, tmp_path)
    gpu.start()
    runpod.pod_status = "RUNNING"
    runpod.exec_stdout = "failed download|0|000\n"
    gpu.tick()
    assert runpod.deleted
    assert gpu.status()["state"] == "error"
    assert not (tmp_path / "gpu.json").exists()


def test_a_ready_gpu_waits_longer_for_the_first_video(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    clock.now += 40 * 60  # started it and walked away
    gpu.tick()
    assert not runpod.deleted
    clock.now += 6 * 60
    gpu.tick()
    assert runpod.deleted


def test_idle_gpu_turns_itself_off(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    with gpu.in_use():  # after the first video, the normal 15 minutes apply
        pass
    clock.now += 14 * 60
    gpu.tick()
    assert not runpod.deleted

    clock.now += 2 * 60
    gpu.tick()
    assert runpod.deleted
    status = gpu.status()
    assert status["state"] == "off"
    assert "15 minutes" in status["message"]


def test_busy_gpu_is_not_turned_off(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    with gpu.in_use():
        clock.now += 60 * 60
        gpu.tick()
        assert not runpod.deleted
    # Finishing a job counts as activity, so the idle time starts again.
    clock.now += 5 * 60
    gpu.tick()
    assert not runpod.deleted


def test_time_limit_turns_it_off_even_after_recent_use(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    for _ in range(19):  # a job every 10 minutes for over 3 hours
        clock.now += 10 * 60
        with gpu.in_use():
            pass
        gpu.tick()
    assert runpod.deleted


def test_stopped_pod_is_deleted(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    runpod.pod_status = "EXITED"  # e.g. stopAt reached while the backend was off
    gpu.tick()
    assert runpod.deleted
    assert gpu.status()["state"] == "off"


def test_stop_deletes_the_pod(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    status = gpu.stop()
    assert runpod.deleted
    assert status["state"] == "off"
    with pytest.raises(ProviderError, match="off"):
        gpu.target()


def test_a_restarted_backend_finds_its_pod_again(runpod, clock, tmp_path):
    ready_manager(runpod, clock, tmp_path)
    again = make_manager(runpod, clock, tmp_path)
    assert again.target().url == "https://pod1-8188.proxy.runpod.net"
    again.tick()  # its first look at the pod: the card must say ready again, not "Checking"
    assert again.status()["state"] == "ready"
    clock.now += 60 * 60
    again.tick()  # and still turns it off when idle
    assert runpod.deleted


def test_cost_so_far(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    clock.now += 30 * 60
    assert gpu.status()["cost_so_far_usd"] == pytest.approx(1.345, abs=0.01)  # half an hour at $2.69/hr


# ----- the H3 workflow ---------------------------------------------------------


@pytest.mark.parametrize(
    ("photo", "video"),
    [
        ((1536, 2048), (768, 1024)),  # 3:4 phone photo, not stretched to 9:16
        ((1920, 1080), (1344, 768)),  # 16:9
        ((1080, 1920), (768, 1344)),  # 9:16
        ((1000, 1000), (768, 768)),
    ],
)
def test_canvas_keeps_the_photos_shape(photo, video):
    assert canvas_size(*photo) == video


@pytest.mark.parametrize(("seconds", "frames"), [(5, 124), (10, 243), (15, 362)])
def test_frame_count_fits_h3s_grid(seconds, frames):
    assert frame_count(seconds) == frames


def test_plain_words_become_a_structured_prompt():
    prompt = write_prompt("She smiles and waves at the camera.\nSound: birds and a light breeze")
    assert prompt.startswith("For the target video, at 0.00 seconds into the target video, <Picture 1>")
    assert "integrated_multimodal_description: [Shot 1] She smiles and waves at the camera." in prompt
    assert "overall_soundscape: birds and a light breeze" in prompt
    assert "non_diegetic_music: N/A" in prompt


def test_a_structured_prompt_is_left_alone():
    text = "For the target video, at 0.00 seconds ... integrated_multimodal_description: [Shot 1] x"
    assert write_prompt(text) == text


def test_best_quality_drops_the_turbo_lora():
    quick = build_workflow("a.png", "p", 768, 1024, 124, 7, 8, True)
    best = build_workflow("a.png", "p", 768, 1024, 124, 7, 20, False)
    assert quick["6"]["class_type"] == "LoraLoaderModelOnly"
    # the realism LoRA sits after the turbo LoRA, or straight after the model for Best
    assert quick["20"]["inputs"]["model"] == ["6", 0] and quick["11"]["inputs"]["model"] == ["20", 0]
    assert quick["20"]["inputs"]["lora_name"] == comfy_h3.REALISM_LORA
    assert "6" not in best
    assert best["10"]["inputs"]["steps"] == 20
    assert best["20"]["inputs"]["model"] == ["2", 0] and best["11"]["inputs"]["model"] == ["20", 0]
    assert best["7"]["inputs"]["prompt"].startswith("r34l1sm. ")
    assert best["7"]["inputs"]["width"] == 768 and best["7"]["inputs"]["length"] == 124


# ----- the H3 provider against a fake ComfyUI ---------------------------------


class FakeComfy:
    def __init__(self, result: dict | None = None) -> None:
        self.result = result or {
            "status": {"status_str": "success", "completed": True, "messages": []},
            "outputs": {"16": {"images": [{"filename": "clip_00001_.mp4", "subfolder": "zuri", "type": "output"}]}},
        }
        self.polls = 0
        self.workflow: dict | None = None
        self.writer: dict | None = None  # the prompt writer's workflow, if it ran
        self.written = "Photorealistic, natural light. [0s-3s] She sprints up the hill, arms pumping. [3s-5s] She runs back down.\nSound: footsteps on gravel\nMusic: none"
        self.auth: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.auth.add(request.headers.get("authorization", ""))
        assert request.url.host == "pod1-8188.proxy.runpod.net"
        path = request.url.path
        if path == "/upload/image":
            return httpx.Response(200, json={"name": "zuri_abc.png", "subfolder": "", "type": "input"})
        if path == "/prompt":
            workflow = json.loads(request.content)["prompt"]
            if any(node["class_type"] == "TextGenerateV2" for node in workflow.values()):
                self.writer = workflow
                return httpx.Response(200, json={"prompt_id": "w1", "number": 1})
            self.workflow = workflow
            return httpx.Response(200, json={"prompt_id": "p1", "number": 2})
        if path == "/history/w1":
            if self.written is None:
                return httpx.Response(200, json={"w1": {"status": {"status_str": "error", "messages": []}, "outputs": {}}})
            return httpx.Response(200, json={"w1": {"status": {"status_str": "success"}, "outputs": {"4": {"text": [self.written]}}}})
        if path == "/history/p1":
            self.polls += 1
            if self.polls == 1:
                return httpx.Response(502)  # Runpod's proxy hiccups: retried
            if self.polls < 4:
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"p1": self.result})
        if path == "/view":
            assert request.url.params["filename"] == "clip_00001_.mp4"
            return httpx.Response(200, content=b"fake-h3-mp4")
        return httpx.Response(404)


@pytest.fixture
def photo(tmp_path, monkeypatch):
    path = tmp_path / "photo.png"
    path.write_bytes(b"\x89PNG fake")
    monkeypatch.setattr(comfy_h3.media, "image_size", lambda _: (1536, 2048))
    return path


def make_provider(gpu: GpuManager, comfy: FakeComfy) -> H3Provider:
    return H3Provider(gpu, poll_interval=0, transport=httpx.MockTransport(comfy))


def test_generate_makes_a_video(runpod, clock, tmp_path, photo):
    gpu = ready_manager(runpod, clock, tmp_path)
    comfy = FakeComfy()
    output = tmp_path / "out.mp4"
    progress: list[int] = []

    result = make_provider(gpu, comfy).generate(
        photo, "she smiles", output, GenerationOptions(duration_seconds=10, seed=42, quality="best"), progress.append
    )

    assert output.read_bytes() == b"fake-h3-mp4"
    assert result.seed == 42
    assert comfy.auth == {f"Bearer {gpu.target().password}"}
    node = comfy.workflow["7"]["inputs"]
    assert (node["width"], node["height"], node["length"]) == (768, 1024, 243)
    assert node["prompt"].startswith("r34l1sm. For the target video")
    # the prompt writer saw the photo, the idea and the length, and its scene went to H3
    writer = comfy.writer["3"]["inputs"]
    assert comfy.writer["1"]["inputs"]["image"] == "zuri_abc.png" and writer["images.image1"] == ["1", 0]
    assert "she smiles" in writer["prompt"] and "10-second video" in writer["prompt"]
    assert "She sprints up the hill" in node["prompt"] and "overall_soundscape: footsteps on gravel" in node["prompt"]
    assert comfy.workflow["1"]["inputs"]["image"] == "zuri_abc.png"
    assert comfy.workflow["10"]["inputs"]["steps"] == 20
    assert progress and all(0 <= p <= 95 for p in progress)


def test_generate_needs_a_ready_gpu(runpod, clock, tmp_path, photo):
    gpu = make_manager(runpod, clock, tmp_path)
    with pytest.raises(ProviderError, match="Start GPU"):
        make_provider(gpu, FakeComfy()).generate(photo, "x", tmp_path / "o.mp4", GenerationOptions(5, None, "quick"))


def test_out_of_memory_is_explained(runpod, clock, tmp_path, photo):
    gpu = ready_manager(runpod, clock, tmp_path)
    comfy = FakeComfy(
        result={
            "status": {
                "status_str": "error",
                "completed": False,
                "messages": [["execution_error", {"node_type": "SamplerCustomAdvanced", "exception_message": "CUDA out of memory"}]],
            },
            "outputs": {},
        }
    )
    with pytest.raises(ProviderError, match="ran out of memory"):
        make_provider(gpu, comfy).generate(photo, "x", tmp_path / "o.mp4", GenerationOptions(15, 1, "best"))


def test_a_job_keeps_the_gpu_busy(runpod, clock, tmp_path, photo):
    gpu = ready_manager(runpod, clock, tmp_path)
    seen: list[bool] = []
    make_provider(gpu, FakeComfy()).generate(
        photo, "x", tmp_path / "o.mp4", GenerationOptions(5, 1, "quick"), lambda _: seen.append(gpu.status()["busy"])
    )
    assert seen and all(seen)
    assert gpu.status()["busy"] is False


# ----- the API -----------------------------------------------------------------


def test_jobs_for_a_gpu_thats_off_are_refused(client, png, runpod, clock, tmp_path):
    gpu = make_manager(runpod, clock, tmp_path)
    client.app.state.providers["h3"] = ProviderEntry(H3Provider(gpu), None)
    try:
        response = client.post(
            "/api/jobs",
            files={"image": ("a.png", png, "image/png")},
            data={"prompt": "wave", "provider": "h3", "duration_seconds": "5"},
        )
    finally:
        del client.app.state.providers["h3"]
    assert response.status_code == 409
    assert "Start GPU" in response.json()["detail"]


def test_gpu_routes_need_a_runpod_key(client):
    assert client.get("/api/gpu").status_code == 404


def test_long_prompts_are_only_for_h3(client, png):
    response = client.post(
        "/api/jobs",
        files={"image": ("a.png", png, "image/png")},
        data={"prompt": "x" * 600, "provider": "mock", "duration_seconds": "2"},
    )
    assert response.status_code == 422
    assert "500" in response.json()["detail"]


# ----- Reference to Video ------------------------------------------------------

from app.providers.comfy_h3 import build_reference_workflow, write_reference_prompt  # noqa: E402
from app.references import pick_photos  # noqa: E402


def test_reference_prompt_points_at_the_pictures():
    prompt = write_reference_prompt("She dances in the rain.\nMusic: slow jazz", 3)
    assert prompt.startswith("Use <Picture 1>, <Picture 2> and <Picture 3> as references")
    assert "She dances in the rain." in prompt
    assert prompt.endswith("Music: slow jazz")
    assert write_reference_prompt("<Picture 1> waves", 2) == "<Picture 1> waves"


def test_reference_workflow_sends_every_photo():
    workflow = build_reference_workflow(["a.png", "b.png", "c.png"], "p", 768, 1344, 124, 3, 4, True)
    node = workflow["7"]["inputs"]
    assert [node[f"ref_images.ref_image_{i}"] for i in range(3)] == [["100", 0], ["101", 0], ["102", 0]]
    assert workflow["101"] == {"class_type": "LoadImage", "inputs": {"image": "b.png"}}
    assert workflow["6"]["inputs"]["lora_name"].startswith("minimax_h3_ref2v_turbo_4step")
    best = build_reference_workflow(["a.png"], "p", 768, 1344, 124, 3, 20, False)
    assert "6" not in best and best["20"]["inputs"]["model"] == ["2", 0] and best["11"]["inputs"]["model"] == ["20", 0]
    assert best["10"]["inputs"]["scheduler"] == "beta"  # the official template's tip for reference videos


def test_photo_choice_starts_with_the_main_photo_and_varies_the_views():
    photos = [
        {"id": "1", "shot": "front"}, {"id": "2", "shot": "front"}, {"id": "3", "shot": "full"},
        {"id": "4", "shot": "side"}, {"id": "5", "shot": "half"},
    ]
    assert [p["id"] for p in pick_photos(photos, "5", 4)] == ["5", "1", "3", "4"]
    assert [p["id"] for p in pick_photos(photos, None, 9)] == ["1", "3", "5", "4", "2"]
    assert pick_photos([], None, 4) == []


def test_generate_from_references(runpod, clock, tmp_path):
    gpu = ready_manager(runpod, clock, tmp_path)
    comfy = FakeComfy()
    refs = []
    for name in ("a.png", "b.png"):
        path = tmp_path / name
        path.write_bytes(b"\x89PNG fake")
        refs.append(path)
    output = tmp_path / "ref.mp4"

    result = make_provider(gpu, comfy).generate_from_references(
        refs, "she waves", "landscape", output, GenerationOptions(5, 9, "quick")
    )

    assert output.read_bytes() == b"fake-h3-mp4"
    assert result.seed == 9
    node = comfy.workflow["7"]["inputs"]
    assert (node["width"], node["height"]) == (1344, 768)
    assert node["prompt"].startswith("r34l1sm. Use <Picture 1> and <Picture 2>")
    assert "reference photo of the character" in comfy.writer["3"]["inputs"]["prompt"]
    assert "ref_images.ref_image_1" in node
    assert comfy.workflow["10"]["inputs"]["steps"] == 4


def test_character_video_needs_h3(client):
    response = client.post("/api/characters/nope/video", data={"prompt": "wave"})
    assert response.status_code == 400


@pytest.mark.parametrize(
    ("aspect", "size"),
    [("portrait", (768, 1344)), ("portrait_3_4", (768, 1024)), ("square", (768, 768)), ("landscape", (1344, 768))],
)
def test_scene_shapes(aspect, size):
    assert canvas_size(*comfy_h3.ASPECTS[aspect]) == size


def test_the_prompt_writer_failing_falls_back_to_the_users_words(runpod, clock, tmp_path, photo):
    gpu = ready_manager(runpod, clock, tmp_path)
    comfy = FakeComfy()
    comfy.written = None  # the writer's job errors
    make_provider(gpu, comfy).generate(photo, "she smiles", tmp_path / "out.mp4", GenerationOptions(5, 1, "quick"))
    assert "[Shot 1] she smiles" in comfy.workflow["7"]["inputs"]["prompt"]


@pytest.mark.parametrize(
    ("idea", "written"),
    [("she smiles", True), ("For the target video, at 0.00 seconds...", False), ("Use <Picture 1> on a beach", False), ("x" * 900, False), ("  ", False)],
)
def test_only_short_plain_ideas_are_rewritten(idea, written):
    assert comfy_h3.needs_writing(idea) is written


@pytest.mark.parametrize(
    ("answer", "kept"),
    [("I'm sorry, but I can't help with that request because it is not something I can do.", None), ("too short", None), (None, None)],
)
def test_declined_or_empty_answers_are_dropped(answer, kept):
    assert comfy_h3.clean_scene(answer) is kept


def test_writer_answers_are_tidied():
    answer = "<think>hmm</think>**Scene:** Photorealistic, handheld. [0s-2s] He jumps over the fence and lands on both feet, knees bending."
    assert comfy_h3.clean_scene(answer).startswith("Photorealistic, handheld.")


# ----- the GPU upscaler (SeedVR2 7B) -------------------------------------------

from app import gpu_upscale  # noqa: E402
from app.gpu_upscale import GpuUpscaler, build_upscale_workflow  # noqa: E402


def test_video_upscale_workflow_follows_the_official_template():
    workflow = build_upscale_workflow("in.mp4", 1080, 5, video=True)
    assert workflow["1"] == {"class_type": "LoadVideo", "inputs": {"file": "in.mp4"}}
    assert workflow["3"]["inputs"]["resize_type"] == "scale shorter dimension"
    assert workflow["3"]["inputs"]["resize_type.shorter_size"] == 1080
    assert workflow["6"]["inputs"]["unet_name"] == "seedvr2_7b_sharp_fp16.safetensors"
    # chunks for memory, sampled in one step, merged, colour-matched, same frame rate
    assert workflow["8"]["class_type"] == "SeedVR2TemporalChunk" and workflow["10"]["inputs"]["latent_image"] == ["8", 0]
    assert workflow["10"]["inputs"]["steps"] == 1
    assert workflow["11"]["inputs"]["temporal_overlap"] == ["8", 1] and workflow["12"]["inputs"]["samples"] == ["11", 0]
    assert workflow["13"]["inputs"]["color_correction_method"] == "lab"
    assert workflow["14"]["inputs"]["fps"] == ["2", 2]
    assert workflow["15"]["class_type"] == "SaveVideo"


def test_image_upscale_workflow_has_no_video_parts():
    workflow = build_upscale_workflow("in.png", 2048, 5, video=False)
    assert workflow["1"]["class_type"] == "LoadImage"
    assert "8" not in workflow and "11" not in workflow and "14" not in workflow
    assert workflow["10"]["inputs"]["latent_image"] == ["7", 0]
    assert workflow["15"]["class_type"] == "SaveImage"


def test_gpu_upscaler_makes_the_video(runpod, clock, tmp_path, monkeypatch):
    gpu = ready_manager(runpod, clock, tmp_path)
    comfy = FakeComfy()
    monkeypatch.setattr(gpu_upscale.media, "probe", lambda _: comfy_h3.media.VideoInfo(854, 480, 24.0, 5.0, True))
    source = tmp_path / "in.mp4"
    source.write_bytes(b"small video")
    progress: list[int] = []
    upscaler = GpuUpscaler(gpu, poll_interval=0, transport=httpx.MockTransport(comfy))
    upscaler.upscale(source, tmp_path / "out.mp4", 24.0, target=720, on_progress=progress.append)
    assert (tmp_path / "out.mp4").read_bytes() == b"fake-h3-mp4"
    assert comfy.workflow["3"]["inputs"]["resize_type.shorter_size"] == 720
    assert comfy.writer is None  # no prompt writer for upscaling
    assert progress and max(progress) <= 95


def test_upscaling_an_upload_needs_the_gpu_upscaler(client):
    response = client.post("/api/upscale", files={"video": ("a.mp4", b"x", "video/mp4")}, data={"target": "1080"})
    assert response.status_code == 400


def test_upscaling_an_upload_needs_the_gpu_on(client, runpod, clock, tmp_path):
    gpu = make_manager(runpod, clock, tmp_path)  # never started
    previous = client.app.state.upscaler
    client.app.state.upscaler = GpuUpscaler(gpu)
    try:
        response = client.post("/api/upscale", files={"video": ("a.mp4", b"x", "video/mp4")}, data={"target": "1080"})
        bad_size = client.post("/api/upscale", files={"video": ("a.mp4", b"x", "video/mp4")}, data={"target": "4000"})
    finally:
        client.app.state.upscaler = previous
    assert response.status_code == 409 and "Start GPU" in response.json()["detail"]
    assert bad_size.status_code == 422


# ----- Replace character on the GPU (H3 Character Swap) -------------------------

from app import gpu_replace  # noqa: E402
from app.gpu_replace import GpuReplacer, build_swap_workflow  # noqa: E402


def test_swap_workflow_follows_the_authors_recipe():
    workflow = build_swap_workflow("clip.mp4", "me.png", "swap", 768, 1344, 124, 3, has_audio=True)
    node = workflow["7"]["inputs"]
    assert node["ref_videos.ref_video_0"] == ["31", 0] and node["ref_images.ref_image_0"] == ["32", 0]
    assert node["ref_video_audios.ref_video_audio_0"] == ["31", 1]
    assert "<Video 1>" in node["prompt"] and "<Picture 1>" in node["prompt"]
    assert workflow["2"]["inputs"]["unet_name"] == "minimax_h3_ref2va_pruned_bf16.safetensors"
    assert workflow["6"]["inputs"]["model"] == ["21", 0] and "8step_v1.0_768p" in workflow["6"]["inputs"]["lora_name"]
    assert workflow["20"]["inputs"]["lora_name"] == "h3_character_swap_v1.5.safetensors"
    assert workflow["11"]["inputs"]["model"] == ["20", 0] and workflow["10"]["inputs"]["model"] == ["20", 0]
    assert (workflow["9"]["inputs"]["sampler_name"], workflow["10"]["inputs"]["scheduler"], workflow["10"]["inputs"]["steps"]) == ("er_sde", "normal", 8)


def test_copy_the_moves_has_no_swap_lora_and_silent_clips_no_soundtrack():
    workflow = build_swap_workflow("clip.mp4", "me.png", "motion", 768, 768, 124, 3, has_audio=False)
    assert "20" not in workflow and workflow["11"]["inputs"]["model"] == ["6", 0]
    assert "ref_video_audios.ref_video_audio_0" not in workflow["7"]["inputs"]


def test_gpu_replacer_makes_the_video(runpod, clock, tmp_path, monkeypatch):
    gpu = ready_manager(runpod, clock, tmp_path)
    comfy = FakeComfy()
    monkeypatch.setattr(gpu_replace.media, "probe", lambda _: comfy_h3.media.VideoInfo(720, 1280, 30.0, 5.0, False))
    monkeypatch.setattr(gpu_replace.media, "to_fps", lambda src, dst, fps: dst.write_bytes(src.read_bytes()))
    scene, photo = tmp_path / "scene.mp4", tmp_path / "me.png"
    scene.write_bytes(b"clip")
    photo.write_bytes(b"photo")
    GpuReplacer(gpu, poll_interval=0, transport=httpx.MockTransport(comfy)).replace(
        scene, photo, tmp_path / "out.mp4", "swap", 5, "high"
    )
    assert (tmp_path / "out.mp4").read_bytes() == b"fake-h3-mp4"
    node = comfy.workflow["7"]["inputs"]
    assert (node["width"], node["height"], node["length"]) == (768, 1344, 124)
    assert not list(tmp_path.glob("out.*.mp4"))  # the 24 fps copy and raw download are cleaned up


def test_replace_on_the_gpu_needs_it_on(client, runpod, clock, tmp_path, png):
    gpu = make_manager(runpod, clock, tmp_path)
    previous = client.app.state.replacer
    client.app.state.replacer = GpuReplacer(gpu)
    try:
        response = client.post(
            "/api/replacements",
            files={"video": ("a.mp4", b"x", "video/mp4"), "image": ("a.png", png, "image/png")},
            data={"mode": "swap", "duration_seconds": "5", "start_seconds": "0", "consent": "true"},
        )
    finally:
        client.app.state.replacer = previous
    assert response.status_code == 409 and "Start GPU" in response.json()["detail"]


def test_best_is_the_default_and_reads_reference_photos_at_full_size():
    assert H3Provider.capabilities.qualities[0].id == "best"
    best = build_reference_workflow(["a.png"], "p", 768, 1344, 124, 3, 20, False, "max")
    assert best["7"]["inputs"]["ref_image_size"] == "max"


# ----- Trimming a long video before upscaling ------------------------------------

import shutil  # noqa: E402
import subprocess  # noqa: E402

from app import media, video_upscale  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def synthetic_video(path, seconds: int, fps: int, size: str = "426x240") -> None:
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate={fps}",
         "-f", "lavfi", "-i", "sine=frequency=440", "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(path)],
        check=True,
    )


@needs_ffmpeg
def test_trim_keeps_the_size_and_sound_and_caps_the_frame_rate(tmp_path):
    source, out = tmp_path / "long.mp4", tmp_path / "part.mp4"
    synthetic_video(source, 12, 60)
    media.trim(source, out, 3, 5)
    info = media.probe(out)
    assert (info.width, info.height) == (426, 240)
    assert abs(info.duration - 5) < 0.2 and round(info.fps) == 30 and info.has_audio


@needs_ffmpeg
def test_upscale_upload_keeps_only_the_chosen_part(client, runpod, clock, tmp_path, monkeypatch):
    long_video = tmp_path / "long.mp4"
    synthetic_video(long_video, 40, 30)
    started = []
    monkeypatch.setattr(video_upscale, "run_video_upscale_job", lambda *args: started.append(args))
    previous = client.app.state.upscaler
    client.app.state.upscaler = GpuUpscaler(ready_manager(runpod, clock, tmp_path))
    try:
        response = client.post(
            "/api/upscale",
            files={"video": ("long.mp4", long_video.read_bytes(), "video/mp4")},
            data={"target": "720", "start_seconds": "8", "seconds": "12"},
        )
        too_late = client.post(
            "/api/upscale",
            files={"video": ("long.mp4", long_video.read_bytes(), "video/mp4")},
            data={"target": "720", "start_seconds": "45"},
        )
    finally:
        client.app.state.upscaler = previous
    assert response.status_code == 202, response.text
    job = client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert abs(job["duration_seconds"] - 12) < 0.3 and job["scene_video_url"].endswith(".source.mp4")
    assert started
    assert too_late.status_code == 422 and "Start earlier" in too_late.json()["detail"]
    assert not list(media_dir(client).glob("*.upload.*"))  # the full upload isn't kept


def media_dir(client):
    from app.config import settings

    return settings.uploads_dir
