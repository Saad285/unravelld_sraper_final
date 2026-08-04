import gradio as gr
import logging
import time
import sys
import os
import base64
import io
from PIL import Image, ImageDraw, ImageFont

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from vton.vton_pipeline import VTONEngine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("VTON_UI")

engine = VTONEngine()

def process_vton(person_img, garment_img, brand, title, tags, is_full_body):
    logger.info("Test UI: Processing VTON Request...")
    
    if person_img is None or garment_img is None:
        return "Error: Please upload both the person and garment images.", None

    person_path = "temp_person.jpg"
    garment_path = "temp_garment.jpg"
    person_img.save(person_path)
    garment_img.save(garment_path)
    
    try:
        result = engine.execute_try_on(person_path, garment_path, title, brand, tags, is_full_body)
        
        if "error" in result:
            return f"❌ Validation Failed: {result['error']}", None
            
        ml_context = result.get("ml_context_used", {})
        prompt = result.get("prompt", "")
        
        output_msg = (
            f"✅ Validation Passed!\n\n"
            f"🧠 ML Context Extracted:\n"
            f"   - Gender: {ml_context.get('gender')}\n"
            f"   - Garment Type: {ml_context.get('garment_type')}\n\n"
            f"🚀 Prompt sent to Modal IDM-VTON:\n"
            f"   {prompt}\n\n"
            f"☁️ Serverless Cloud GPU Response:\n"
            f"   {result.get('message', 'Success')}"
        )
        
        # --- Decode Real Output Image from Cloud GPU ---
        if "result_image" in result:
            img_data = base64.b64decode(result["result_image"])
            final_img = Image.open(io.BytesIO(img_data))
        else:
            final_img = Image.new('RGB', (person_img.width, person_img.height), color = (240, 248, 255))
            d = ImageDraw.Draw(final_img)
            d.text((50, person_img.height//2), "Simulated VTON Output", fill=(255, 0, 0))
        
        return output_msg, final_img
        
    except Exception as e:
        return f"System Error: {e}", None

with gr.Blocks(title="StyleScout VTON Tester") as demo:
    gr.Markdown("# 👗 StyleScout Virtual Try-On (VTON) Tester")
    gr.Markdown("Upload a picture of yourself and a garment. The AI will validate the images, extract context via ML, and invoke the Modal Cloud GPU.")
    
    with gr.Row():
        with gr.Column():
            person_input = gr.Image(type="pil", label="1. Upload Person Image (Full Body/Half Body)")
            garment_input = gr.Image(type="pil", label="2. Upload Garment Image")
            
        with gr.Column():
            brand_input = gr.Textbox(label="Brand Name", value="alkaram")
            title_input = gr.Textbox(label="Product Title", value="RTW | SHIRT & CULOTTE")
            tags_input = gr.Textbox(label="Product Tags", value="2-piece, women, summer")
            
            full_body_check = gr.Checkbox(label="Use Full-Body Mask (For Eastern Suits / Dresses)", value=False)
            
            submit_btn = gr.Button("Try It On!", variant="primary")
            
            output_text = gr.Textbox(label="System Output Logs", lines=10)
            output_image = gr.Image(type="pil", label="3. Final VTON Output Image")

    submit_btn.click(
        fn=process_vton, 
        inputs=[person_input, garment_input, brand_input, title_input, tags_input, full_body_check], 
        outputs=[output_text, output_image]
    )

if __name__ == "__main__":
    demo.launch(server_name="127.0.0.1", server_port=7860)
