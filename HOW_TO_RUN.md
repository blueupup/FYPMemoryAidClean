# How to run MemoryAid on a new laptop

You need a **Windows 10 or 11** laptop with a webcam, an **internet connection**, and about **3 GB of free space**.

## 1. Install Python 3.12

1. Go to https://www.python.org/downloads/windows/ and download the **Windows installer (64-bit)** for any **Python 3.12** version. Other versions (3.11, 3.13) will not work.
2. Run the installer, tick **"Add python.exe to PATH"** at the bottom of the first screen, then click **Install Now**.

## 2. Download MemoryAid

1. Go to https://github.com/blueupup/FYPMemoryAidClean
2. Click the green **Code** button, then **Download ZIP**.
3. Right-click the downloaded ZIP file, choose **Extract All**, and extract it to a short path such as `C:\MemoryAid`.
   Avoid long paths like a deep Downloads or OneDrive folder: some files inside have very long names and Windows refuses paths over 260 characters.

## 3. Run the setup (once)

1. Open the extracted folder and double-click **`setup.bat`**.
   If Windows warns that the file came from the internet, choose **Run** (or **More info**, then **Run anyway**).
2. Wait. It downloads about 1.5 GB and takes **15 to 25 minutes**. Some steps show no new text for a minute or two; this is normal, do not close the window.
3. It is done when the window says **"Setup finished"**. Press any key to close it.

If it says **"Setup stopped"** instead, read the message above that line, fix the problem (usually the internet connection, or Python not being 3.12), and double-click `setup.bat` again. It continues from where it stopped.

## 4. Start MemoryAid

Double-click **`Memory Aid.bat`**. The button says "Getting ready..." for a few seconds while the models load.

To open it straight in video call mode instead, double-click **`Memory Aid (video call).bat`**.

## 5. First use

Nobody is added on a new laptop yet:

1. Press **Family**, then **Add a person**, and add each person with one or more clear photos.
2. When the Family screen says it "has not been adjusted for this list of people yet", press **Adjust now**.
3. Press **Back**, then **Who is this?** (or the space bar) with someone in front of the camera.
