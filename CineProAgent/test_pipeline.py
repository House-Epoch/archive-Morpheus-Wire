"""Test the CineProAgent pipeline with the full screenplay input."""
import requests
import json

# Full screenplay input
SCREENPLAY = """A virtuous courtesan in feudal China stakes her freedom on a strategic game of Go against a military general, using wit and allure to escape her gilded cage and find true love with a humble florist.

Scene 1:
Mei's private chamber overlooking the merchant district
The first light of dawn filters through the latticed windows of [CHAR_MEI]'s chamber, casting delicate shadows across the silk tapestries that adorn the walls of the [LOC_LIXUAN_BROTHEL_DIR_E]. She kneels at her vanity, her reflection caught between ornate bronze mirrors that multiply her image into infinity—a beautiful prisoner repeated endlessly. The scent of jasmine incense mingles with the distant aroma of steaming rice and morning tea from the [LOC_MERCHANT_DISTRICT] below, where vendors are already preparing for another day of bustling commerce.
[CHAR_MEI] sets down her jade comb and moves to the arched balcony doors, her silk sleeping robes whispering against the polished wooden floors. The morning air carries the sounds of awakening life: cart wheels on cobblestones, merchants calling their wares, the gentle splash of water as someone tends to their morning ablutions. But her eyes seek only one sight across the narrow street—the modest [LOC_FLOWER_SHOP] where [CHAR_LIN] emerges like clockwork, carrying a ceramic watering vessel with the reverence of a temple priest bearing sacred wine.

Scene 2:
Interior workspace behind the main display area
The interior of [CHAR_LIN]'s [LOC_FLOWER_SHOP_DIR_E] breathes with humid warmth, shelves lined with ceramic pots housing orchids in various stages of bloom. Shafts of filtered sunlight pierce through bamboo screens, illuminating droplets of moisture that cling to emerald leaves like morning pearls. [CHAR_LIN] moves between his charges with methodical precision, checking soil dampness with his fingertips, adjusting the angle of pots to catch optimal light.
A shadow falls across his doorway, and he glances up to see [CHAR_MEI] standing at the entrance, her morning robes replaced by a modest day dress of pale blue silk that still marks her as belonging to the [LOC_LIXUAN_BROTHEL]. Her hands clasp nervously before her, and she seems smaller somehow, away from the commanding presence she projects from her elevated chamber window.

Scene 3:
Mei's private chamber, late afternoon
The afternoon sun slants through the latticed windows of [CHAR_MEI]'s chamber, casting geometric patterns across the low lacquered table where she has arranged the Go board with meticulous care. Each black and white stone sits in its wooden bowl like polished river rocks, waiting to become weapons in the battle for her freedom.
[CHAR_GENERAL_ZHOA] enters with the measured stride of a man accustomed to command, his military bearing evident even in civilian robes of deep crimson silk. His eyes survey the room with tactical assessment before settling on [CHAR_MEI], who kneels beside the game board in a kimono of midnight blue adorned with silver cherry blossoms.

Scene 4:
Mei's private chamber, the Go game in progress
The Go stones click against the wooden board with the rhythm of a measured heartbeat, each placement deliberate and weighted with consequence. [CHAR_GENERAL_ZHOA] studies the emerging pattern of black and white territories with the same intensity he once brought to battlefield maps.
[CHAR_MEI] rises gracefully from her cushion, the midnight blue fabric of her kimono rustling like autumn leaves as she moves to the tea service arranged on a side table. Her movements are choreographed poetry, each gesture designed to draw his attention from the strategic warfare unfolding on the board.

Scene 5:
Mei's private chamber, the Go game reaching its climax
The candles have burned lower, their wax pooling in golden tears around the brass holders as [CHAR_GENERAL_ZHOA] places his final stone with the decisive click of conquest. The Go board sprawls between them like a miniature battlefield where white territories lie strangled by advancing black armies.
"The game concludes, honored courtesan," [CHAR_GENERAL_ZHOA] announces, his voice carrying the satisfaction of a commander who has routed his enemy.

Scene 6:
Interior workspace, early morning after the game
The first pale light of dawn finds [CHAR_LIN] already among his orchids, but his usual methodical routine falters when he discovers [CHAR_MEI] huddled against his shop's doorframe like a broken bird seeking shelter. Her midnight blue kimono, wrinkled from the night's defeat, pools around her on the cold stone threshold.
"I lost," she whispers, the words barely audible above the morning sounds of the awakening [LOC_MERCHANT_DISTRICT]. "I gambled everything and lost."

Scene 7:
Main entrance hall leading to Mei's chamber
The polished marble floors of the [LOC_LIXUAN_BROTHEL_DIR_E]'s entrance hall reflect the morning light streaming through ornate windows. [CHAR_GENERAL_ZHOA] strides through the carved doorway with military precision, his crimson robes billowing behind him as he comes to collect his prize.
But [CHAR_LIN] steps forward, his quiet presence filling the ornate space with surprising power. "She is not property to be won or lost," he says, his voice steady as bedrock.

Scene 8:
Garden courtyard behind the main shop, bathed in afternoon sunlight
The afternoon sun filters through the bamboo lattice overhead, casting dappled shadows across the small garden courtyard behind [CHAR_LIN]'s [LOC_FLOWER_SHOP_DIR_E] where [CHAR_MEI] kneels beside a row of newly planted orchid seedlings. Her hands, once soft and pale from a life of careful preservation, now bear the honest soil stains of cultivation, her fingers learning the patient art of coaxing life from earth and seed. The emerald silk dress that marked her as [CHAR_GENERAL_ZHOA]'s intended bride has been replaced by simple cotton robes the color of morning mist, practical garments that speak of chosen purpose rather than imposed identity.
[CHAR_LIN] approaches carrying a ceramic watering vessel, the same reverent care in his movements that first captured her attention from her chamber window in the [LOC_LIXUAN_BROTHEL]. But now she is part of the ritual rather than merely its observer, her presence transforming his solitary devotion into shared communion. "The white orchid shows new growth," he murmurs, settling beside her with the easy intimacy of two gardeners who have learned to tend beauty together.
She looks up from the delicate green shoots emerging from rich soil, her eyes bright with the contentment that comes from being valued for her gentle touch with growing things rather than her ability to please demanding clients. The sounds of the [LOC_MERCHANT_DISTRICT] drift over the courtyard walls—cart wheels and merchant calls, the eternal commerce of the city—but they seem distant now, part of a world she observes rather than one that owns her.
"I never knew freedom could feel so much like coming home," she whispers, her hand finding his among the orchid pots, their fingers intertwining like roots seeking common ground in fertile earth.
"""

def test_stage():
    """Test staging only."""
    print("=" * 60)
    print("TESTING STAGING ENDPOINT")
    print("=" * 60)
    
    response = requests.post(
        "http://127.0.0.1:8000/api/cinepro/stage",
        json={"content": SCREENPLAY}
    )
    
    if response.status_code == 200:
        data = response.json()
        print(f"Session ID: {data['session_id']}")
        print(f"Scenes found: {len(data['staged']['scenes'])}")
        print(f"Cost estimate: ${data['estimate']['total']:.4f}")
        for scene in data['staged']['scenes'][:2]:
            print(f"\n  Scene {scene['id']}: {scene.get('title', 'Untitled')}")
            print(f"    Frames: {len(scene.get('frames', []))}")
        print("\n  ... (more scenes)")
        return data
    else:
        print(f"ERROR: {response.status_code}")
        print(response.text)
        return None

def test_generate():
    """Test full generation with all generators."""
    print("\n" + "=" * 60)
    print("TESTING FULL GENERATION (all generators)")
    print("=" * 60)
    
    response = requests.post(
        "http://127.0.0.1:8000/api/cinepro/generate",
        json={
            "content": SCREENPLAY,
            "input_type": "text",
            "generators": ["image", "video", "dialogue", "sound"]
        },
        timeout=300  # 5 minute timeout for full generation
    )
    
    if response.status_code == 200:
        data = response.json()
        print(f"Session ID: {data['session_id']}")
        print(f"Status: {data['status']}")
        print(f"\nOutputs generated:")
        for gen_type, output in data.get('outputs', {}).items():
            if output:
                print(f"  - {gen_type}: Generated")
        print(f"\nCosts:")
        costs = data.get('costs', {})
        if costs.get('total'):
            print(f"  Total: ${costs['total'].get('cost', 0):.4f}")
        return data
    else:
        print(f"ERROR: {response.status_code}")
        print(response.text)
        return None

if __name__ == "__main__":
    # First test staging
    stage_result = test_stage()
    
    if stage_result:
        # Then test full generation
        print("\nProceeding with full generation...")
        gen_result = test_generate()
        
        if gen_result:
            print("\n" + "=" * 60)
            print("PIPELINE TEST COMPLETE!")
            print("=" * 60)

