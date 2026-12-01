#
# Copyright (c) 2020-2024 Key4hep-Project.
#
# This file is part of Key4hep.
# See https://key4hep.github.io/key4hep-doc/ for further info.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

# This steering file runs ACTS CKF tracking (k4ActsTracking) starting from a file with digitised collections
# It will not work with a file that has been obtained directly with ddsim

#
# ACTS tracking for ALFA_o1_v00: VTX barrel (system 2, 5 layers, r = 13-36 mm)
# + OTBar (system 3, 16 readout layers = 4 physical layers x {bottom, top} sensor x {even, odd} stave)
#
# Input: output of DDPlanarDigi/options/runDDPlanarDigi_VTX_OTBar.py
# Needs: k4ActsTracking with the ALFA_o1_v00 blueprint (DD4hepBlueprintConstruction.cpp + ActsGeoSvc.cpp)
#
# Geometry (built once by ActsGeoSvc at initialize, from the blueprint):
#   beam-pipe placeholder (r < 10 mm) -> VTX (5 ACTS layers, one per DetElement layer_<L>_1)
#   -> OTBar (4 ACTS layers, one per DetElement layer_<L>_0, each holding the 4 readout layer IDs 4L..4L+3)
#
#   NOTE: with the original vertex geometry (curved sensors faceted into TGeoTrd1 pieces, nsegments > 1)
#   ActsGeoSvc throws "TGeoTrd1 -> PlaneSurface ..." at initialize. Use the boxSegments geometry until
#   that is fixed.
#
# Strategy:
#   1. merge the VTX and OTBar hits (and their relations) into one collection each -- ACTS finds the
#      surface of every hit from its cellID, so the subdetectors need not be kept apart
#   2. seeding: triplets of hits in the seeding sensors (default: VTX, for prompt tracks)
#   3. CKF: follow each seed outwards through all layers, picking up compatible hits (Kalman filter),
#      i.e. the VTX -> OTBar extension happens inside the same step
#   4. output: CKF tracks + the seeds they started from
#
import os

from Gaudi.Configuration import INFO, DEBUG
from k4FWCore import ApplicationMgr, IOSvc
from Configurables import (EventDataSvc, GeoSvc, ActsGeoSvc, CollectionMerger, CKFTrackingAlg)

tag = "Single_MuonMinus_100GeV_MDI_ECAL_TRACKER_VTX_matchedtoALFASteeringFile_nighlty"
digiDir = "/afs/cern.ch/user/k/kenakkal/k4Reco/k4Reco/DDPlanarDigi"

eds = EventDataSvc("EventDataSvc")

geoservice = GeoSvc("GeoSvc")
geoservice.detectors = ["/afs/cern.ch/user/k/kenakkal/ALFA-config/FCCee/ALFA/compact/ALFA_o1_v00/ALFA_o1_v00.xml"]
geoservice.OutputLevel = INFO
geoservice.EnableGeant4Geo = False

# Converts the DD4hep geometry into the ACTS tracking geometry (via the ALFA_o1_v00 blueprint)
actsgeoservice = ActsGeoSvc("ActsGeoSvc")
actsgeoservice.BuildCaloSurfaces = False   # tracker only for now (no ECAL face volumes)
actsgeoservice.MaterialMapFile = ""        # no material map yet -> tracking sees no passive material
actsgeoservice.UseDD4hepBField = False     # constant field, taken from DD4hep at the origin
actsgeoservice.DumpVisualization = os.environ.get("ACTS_DUMP_OBJ", "0") == "1"
actsgeoservice.ObjVisFileName = f"alfaActsGeometry_{tag}.obj"
actsgeoservice.OutputLevel = INFO

iosvc = IOSvc()
iosvc.Input = os.environ.get("ACTS_INPUT", f"{digiDir}/alfaTrackerDigi_{tag}.root")
iosvc.Output = os.environ.get("ACTS_OUTPUT", f"alfaTrackerACTSTracking_{tag}.root")

VTX = "VTXDigiHits"
OTB = "OTBarDigiHits"

# 1) merge hits and relations (same order in both lists)
hitMerger = CollectionMerger("MergeTrackerHits")
hitMerger.InputCollections = [VTX, OTB]
hitMerger.OutputCollection = "AllTrackerHits"

relMerger = CollectionMerger("MergeTrackerHitRelations")
relMerger.InputCollections = ["VTXHitRelations", "OTBarHitRelations"]
relMerger.OutputCollection = "AllTrackerHitRelations"

# 2) + 3) seeding and CKF
tracking = CKFTrackingAlg("CKFTracking")
tracking.InputTrackerHitCollection = hitMerger.OutputCollection
tracking.InputTrackerHitRelationCollection = relMerger.OutputCollection
tracking.OutputTrackCollection = "ACTSTracks"
tracking.OutputSeedCollection = "ACTSTrackSeeds"
tracking.RunCKF = True                     # False = stop after seeding (useful to debug seeding alone)

# Seeding region: "vtx" (default) or "otbar" (inner two OTBar staves) -- all lengths in mm
SEED_IN = os.environ.get("ACTS_SEED_IN", "vtx")

seeding = {
    # VTX layers at r ~ 13-36 mm, |z| up to ~255 mm. Layers 1 and 2 are only ~5 mm apart in r,
    # so DeltaRMin must be below that (the CLD default of 5 mm would cut those doublets).
    "vtx": {
        "SeedingSensorsCellIDs": ["system:2"],
        "SeedFinding_RMax": 50,
        "SeedFinding_ZMax": 300,
        "SeedFinding_DeltaRMin": 3,
        "SeedFinding_DeltaRMax": 30,
    },
    # Inner two OTBar staves = readout layer IDs 0-7 (bottom/top x even/odd stave), r ~ 0.77-1.2 m,
    # |z| up to 1345 mm. Bottom and top sensors of one stave are ~50 mm apart.
    "otbar": {
        "SeedingSensorsCellIDs": ["system:3,layer:0|1|2|3|4|5|6|7"],
        "SeedFinding_RMax": 1300,
        "SeedFinding_ZMax": 1400,
        "SeedFinding_DeltaRMin": 20,
        "SeedFinding_DeltaRMax": 600,
    },
}
for prop, value in seeding[SEED_IN].items():
    setattr(tracking, prop, value)

# Seed quality (same starting values as the k4ActsTracking CLD example)
tracking.SeedFinding_MinPt = 500           # MeV
tracking.SeedFinding_ImpactMax = 3         # mm, max d0 of a seed
tracking.SeedFinding_CollisionRegion = 6   # mm, max |z0| of a seed
tracking.SeedFinding_SigmaScattering = 50
tracking.SeedFinding_RadLengthPerSeed = 0.1

# CKF hit selection
tracking.CKF_Chi2CutOff = 10               # max chi2 for a hit to be added to the track
tracking.CKF_NumMeasurementsCutOff = 1     # keep only the best hit per surface
tracking.OutputLevel = DEBUG

ApplicationMgr(
    TopAlg=[hitMerger, relMerger, tracking],
    EvtSel="NONE",
    EvtMax=int(os.environ.get("ACTS_NEVT", "-1")),
    ExtSvc=[eds, geoservice, actsgeoservice],
    OutputLevel=DEBUG,
)