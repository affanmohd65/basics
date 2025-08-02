import streamlit as st
import cv2
import numpy as np
import subprocess
import platform
from PIL import Image
import math

# Configure Streamlit page
st.set_page_config(
    page_title="Hand Gesture Volume Control (OpenCV)",
    page_icon="🎵",
    layout="wide"
)

class VolumeController:
    def __init__(self):
        self.system = platform.system()
    
    def set_volume(self, volume_percent):
        """Set system volume based on the operating system"""
        try:
            if self.system == "Windows":
                # Windows - using PowerShell (no additional software needed)
                cmd = f'powershell -c "(New-Object -comObject WScript.Shell).SendKeys([char]175)"' if volume_percent > 50 else f'powershell -c "(New-Object -comObject WScript.Shell).SendKeys([char]174)"'
                # Alternative: direct volume setting
                volume_level = int(volume_percent * 65535 / 100)
                ps_script = f'''
                Add-Type -TypeDefinition '
                using System.Runtime.InteropServices;
                [Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
                interface IAudioEndpointVolume {{
                    int NotImpl1(); int NotImpl2(); int NotImpl3(); int NotImpl4(); int NotImpl5(); int NotImpl6();
                    int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
                    int NotImpl8(); int GetMasterVolumeLevelScalar(out float pfLevel);
                }}
                [Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
                interface IMMDevice {{ int Activate(ref System.Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev); }}
                [Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
                interface IMMDeviceEnumerator {{ int NotImpl1(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint); }}
                [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject {{ }}
                public class AudioUtils {{ public static IAudioEndpointVolume GetVolumeObject() {{
                IMMDeviceEnumerator deviceEnumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorComObject());
                IMMDevice speakers; deviceEnumerator.GetDefaultAudioEndpoint(0, 0, out speakers);
                System.Guid IID_IAudioEndpointVolume = typeof(IAudioEndpointVolume).GUID;
                IAudioEndpointVolume ao; speakers.Activate(ref IID_IAudioEndpointVolume, 0, 0, out ao); return ao; }} }}
                '
                [AudioUtils]::GetVolumeObject().SetMasterVolumeLevelScalar({volume_percent/100}, [System.Guid]::Empty)
                '''
                subprocess.run(["powershell", "-Command", ps_script], capture_output=True, shell=True)
                
            elif self.system == "Darwin":  # macOS
                volume = volume_percent / 100.0
                subprocess.run(["osascript", "-e", f"set volume output volume {volume * 100}"], 
                             capture_output=True)
            elif self.system == "Linux":
                volume = volume_percent
                subprocess.run(["amixer", "-D", "pulse", "sset", "Master", f"{volume}%"], 
                             capture_output=True)
        except Exception as e:
            st.error(f"Volume control error: {e}")

class HandDetector:
    def __init__(self):
        # Initialize background subtractor for motion detection
        self.bg_subtractor = cv2.createBackgroundSubtractorMOG2(detectShadows=True)
        
    def find_hands(self, frame):
        """Simple hand detection using color and contour analysis"""
        # Convert to HSV for better color detection
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        
        # Define skin color range in HSV
        lower_skin = np.array([0, 20, 70], dtype=np.uint8)
        upper_skin = np.array([20, 255, 255], dtype=np.uint8)
        
        # Create mask for skin color
        skin_mask = cv2.inRange(hsv, lower_skin, upper_skin)
        
        # Apply morphological operations to clean up the mask
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_OPEN, kernel)
        skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_CLOSE, kernel)
        
        # Find contours
        contours, _ = cv2.findContours(skin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        hand_contours = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if area > 5000:  # Filter small contours
                hand_contours.append(contour)
        
        return hand_contours, skin_mask
    
    def get_finger_positions(self, contour):
        """Estimate finger positions from hand contour"""
        # Find convex hull and defects
        hull = cv2.convexHull(contour, returnPoints=False)
        defects = cv2.convexityDefects(contour, hull)
        
        finger_tips = []
        
        if defects is not None:
            for i in range(defects.shape[0]):
                s, e, f, d = defects[i, 0]
                start = tuple(contour[s][0])
                end = tuple(contour[e][0])
                far = tuple(contour[f][0])
                
                # Calculate lengths of all sides of triangle
                a = math.sqrt((end[0] - start[0])**2 + (end[1] - start[1])**2)
                b = math.sqrt((far[0] - start[0])**2 + (far[1] - start[1])**2)
                c = math.sqrt((end[0] - far[0])**2 + (end[1] - far[1])**2)
                
                # Calculate angle
                angle = math.acos((b**2 + c**2 - a**2) / (2*b*c)) * 57
                
                # If angle is less than 90 degrees, treat as finger
                if angle <= 90:
                    finger_tips.extend([start, end])
        
        # Remove duplicates and return top 2 points (likely thumb and index finger)
        unique_tips = []
        for tip in finger_tips:
            is_duplicate = False
            for existing_tip in unique_tips:
                if abs(tip[0] - existing_tip[0]) < 30 and abs(tip[1] - existing_tip[1]) < 30:
                    is_duplicate = True
                    break
            if not is_duplicate:
                unique_tips.append(tip)
        
        # Sort by y-coordinate and return top 2 (highest points)
        unique_tips.sort(key=lambda x: x[1])
        return unique_tips[:2] if len(unique_tips) >= 2 else []

def calculate_distance(point1, point2):
    """Calculate Euclidean distance between two points"""
    return math.sqrt((point1[0] - point2[0])**2 + (point1[1] - point2[1])**2)

def main():
    st.title("🎵 Hand Gesture Volume Control (OpenCV Version)")
    st.markdown("Control your system volume using hand gestures! Show your hand and adjust finger positions.")
    
    # Sidebar controls
    st.sidebar.title("Settings")
    min_distance = st.sidebar.slider("Minimum Distance (pixels)", 20, 100, 50)
    max_distance = st.sidebar.slider("Maximum Distance (pixels)", 100, 400, 250)
    sensitivity = st.sidebar.slider("Detection Sensitivity", 1, 10, 5)
    
    # Initialize components
    volume_controller = VolumeController()
    hand_detector = HandDetector()
    
    # Create columns for layout
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.subheader("Camera Feed")
        frame_placeholder = st.empty()
    
    with col2:
        st.subheader("Volume Control")
        volume_placeholder = st.empty()
        distance_placeholder = st.empty()
        status_placeholder = st.empty()
    
    # Camera controls
    start_button = st.button("Start Camera")
    stop_button = st.button("Stop Camera")
    
    if start_button:
        st.session_state.camera_active = True
    if stop_button:
        st.session_state.camera_active = False
    
    # Initialize session state
    if 'camera_active' not in st.session_state:
        st.session_state.camera_active = False
    
    if st.session_state.camera_active:
        # Initialize webcam
        cap = cv2.VideoCapture(0)
        
        if not cap.isOpened():
            st.error("Cannot access camera. Please check camera permissions.")
            return
        
        frame_count = 0
        
        while st.session_state.camera_active:
            ret, frame = cap.read()
            if not ret:
                st.error("Failed to read from camera")
                break
            
            # Flip frame horizontally for mirror effect
            frame = cv2.flip(frame, 1)
            
            volume_percent = 0
            distance = 0
            
            # Detect hands every few frames to improve performance
            if frame_count % sensitivity == 0:
                hand_contours, skin_mask = hand_detector.find_hands(frame)
                
                if hand_contours:
                    # Get the largest contour (likely the hand)
                    largest_contour = max(hand_contours, key=cv2.contourArea)
                    
                    # Draw hand contour
                    cv2.drawContours(frame, [largest_contour], -1, (0, 255, 0), 2)
                    
                    # Get finger positions
                    finger_tips = hand_detector.get_finger_positions(largest_contour)
                    
                    if len(finger_tips) >= 2:
                        # Calculate distance between first two detected points
                        distance = calculate_distance(finger_tips[0], finger_tips[1])
                        
                        # Map distance to volume
                        volume_percent = np.interp(distance, [min_distance, max_distance], [0, 100])
                        volume_percent = max(0, min(100, volume_percent))
                        
                        # Set system volume
                        volume_controller.set_volume(volume_percent)
                        
                        # Draw connection line and points
                        cv2.line(frame, finger_tips[0], finger_tips[1], (255, 0, 0), 3)
                        cv2.circle(frame, finger_tips[0], 10, (255, 0, 0), -1)
                        cv2.circle(frame, finger_tips[1], 10, (255, 0, 0), -1)
                        
                        # Label the points
                        cv2.putText(frame, 'Finger 1', (finger_tips[0][0]-30, finger_tips[0][1]-20), 
                                  cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                        cv2.putText(frame, 'Finger 2', (finger_tips[1][0]-30, finger_tips[1][1]-20), 
                                  cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            
            # Display volume and distance on frame
            cv2.putText(frame, f'Volume: {int(volume_percent)}%', 
                      (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            cv2.putText(frame, f'Distance: {int(distance)}px', 
                      (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            # Update Streamlit display
            frame_placeholder.image(frame, channels="BGR")
            
            # Update metrics
            with volume_placeholder.container():
                st.metric("Volume", f"{int(volume_percent)}%")
                st.progress(volume_percent / 100)
            
            with distance_placeholder.container():
                st.metric("Distance", f"{int(distance)}px")
            
            with status_placeholder.container():
                if distance > 0:
                    st.success("✅ Hand Detected")
                else:
                    st.warning("⚠️ Show your hand to the camera")
            
            frame_count += 1
        
        cap.release()
    
    # Instructions
    st.markdown("---")
    st.subheader("Instructions")
    st.markdown("""
    1. Click **Start Camera** to begin
    2. Show your hand to the camera with fingers visible
    3. Move your fingers **closer together** to decrease volume
    4. Move your fingers **farther apart** to increase volume
    5. Adjust sensitivity and distance thresholds in the sidebar
    6. Ensure good lighting for better detection
    """)
    
    st.info("💡 **Note**: This version uses OpenCV-only hand detection, which is more reliable but less precise than MediaPipe.")

if __name__ == "__main__":
    main()