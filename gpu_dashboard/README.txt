Llama GUI for Windows | NVIDIA CUDA + Intel Arc A750 Vulkan
Built for thomas9120/LLama-GUI revision 4ef4892. Keep the original installed.

1. Shut down every GUI launched with the older multi-GPU launcher. Closing
   browser tabs alone leaves servers running. Wait for its console to close.
2. Run Start-GPUs.bat. Check Intel Arc A750 and optionally the RTX card.
   Choose starting GUI and API ports. Busy ports are skipped independently.
3. Click Launch selected. The first Arc launch offers to download the latest
   Windows x64 Vulkan build from ggml-org/llama.cpp and check its SHA-256.
   Leave the console open. Your selections are saved after successful setup.
4. The dashboard opens in one browser tab. Choose a model in Quick Launch and enable GPU
   offloading. For the A750, start with a small 4-bit 7B model and 4096 context.
   Check the process log for Vulkan and offloaded layers. Stop each GUI using
   its shutdown control. Avoid launching another copy using the same GPU.

If automatic setup fails, visit https://github.com/ggml-org/llama.cpp/releases
Download llama-bNNNN-bin-win-vulkan-x64.zip (NNNN is the build number).
Extract the complete build so llama-server.exe and its DLLs sit directly inside
%LOCALAPPDATA%\LlamaGPU\Vulkan or set LLAMA_VULKAN_DIR to their absolute folder.
Never unpack Vulkan over the original CUDA installation. Device detection uses
llama-server.exe --list-devices and requires exactly one Intel Arc A750 match.
The picker always offers A750. Its availability is verified on launch.
The Arc worker uses the Custom backend and explicit Vulkan device selection.
Do not switch backend or add device overrides in the worker. Original CUDA
settings are preserved. Models are shared. Each card gets a private config and
initial preset copy in %LOCALAPPDATA%\LlamaGPU. Stop all before updates.
The optional GPU0_PRESET and GPU1_PRESET variables use the launcher's indices
(Arc after NVIDIA). Use only trusted presets. Leave blank for manual startup.
smoke.py requires Node and the installed Python venv. It simulates the devices
and uses temporary worker directories. Run node --test bridge.test.cjs too.
