# RE5C86L1 kernel inputs

Realme P1 5G (RMX3870) and Narzo 70 5G (RMX3869), MT6877, Android 15 .940.

Install Python 3.8+ and the host `lz4` command. Use one model's original `boot.img`, `vendor_boot.img` and `dtbo.img` in the same directory. Run the matching command here.

```sh
python3 import-kernel.py --model RMX3870 --images /path/to/p1/images
python3 import-kernel.py --model RMX3869 --images /path/to/narzo/IMAGES
```

The importer checks pinned SHA-256 digests and boot header v4 layouts. The DTBO check includes the model-specific trailer and accepts zero padding up to 8 MiB. Each local model directory holds the original `boot.img`, `dtbo.img`, raw `mt6877.dtb` and platform ramdisk `platform.cpio.lz4`. The importer verifies the decompressed archive and stages `platform/first_stage_ramdisk/fstab.mt6877`, 227 kernel modules and five module lists under `platform/lib/modules/`. Git ignores every generated file. The device build copies these files to its default platform ramdisk and supplies its own recovery fragment.

## Source references

`sources.xml` pins Realme's Android V [kernel](https://github.com/realme-kernel-opensource/realme_narzo70_narzo70pro_12_P15G-11pro5G-11pro_plus5G-AndroidV-kernel-source/tree/3f8c67924fc9742e1be26581f5af6e9658598607) and [vendor modules](https://github.com/realme-kernel-opensource/realme_narzo70_narzo70pro_12_P15G-11pro5G-11pro_plus5G-AndroidV-vendor-source/tree/b28a334a4c87797a506411c70556286941213322) for optional study. From the Android checkout, copy this XML to `.repo/local_manifests/re5c86l1-kernel.xml` and run the following to inspect both revisions.

```sh
repo sync -c kernel/realme/RE5C86L1 kernel/realme/RE5C86L1/kernel-6.6
```

The public kernel is 6.6.30. Stock .940 runs `6.6.82-android15-8-o-g125f9846e4d8-4k` with module version checks enabled. Keep the stock kernel, platform ramdisk and matching `vendor_dlkm`, `odm_dlkm` and `system_dlkm` together until a source build and its module ABI are verified. Import checks alone cannot establish bootability.
