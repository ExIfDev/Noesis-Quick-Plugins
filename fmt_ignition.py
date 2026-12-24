#Written by Aexadev on 23/12/2026 - 24/12/2026

#Ignition

from inc_noesis import *
import noesis, rapi # type: ignore
import os
import struct


def registerNoesisTypes():
    hTex = noesis.register("Ignition texture", ".tex")
    noesis.setHandlerTypeCheck(hTex, ChkTex)
    noesis.setHandlerLoadRGBA(hTex, LoadTex)
    
    hMdl = noesis.register("Ignition model", ".igmo")
    noesis.setHandlerTypeCheck(hMdl, ChkMdl)
    noesis.setHandlerLoadModel(hMdl, LoadMdl)
    
    harc = noesis.register("Ignition mesh index", ".plc") #it actually stands for placement
    noesis.setHandlerTypeCheck(harc, ChkPak)
    noesis.setHandlerExtractArc(harc, LoadArc)
    
    return 1
def ChkPak(data):
    bs  = NoeBitStream(data)
    val = bs.readUInt()
    return 1 if val*20 == len(data)-4 else 0

def ChkTex(data):
    bs  = NoeBitStream(data)
    bs.seek(len(data)-64)
    val = bs.readBytes(64)
    return 1 if not any(val) else 0

def ChkMdl(data):
    bs  = NoeBitStream(data)
    val = bs.readInt64()
    return 1 if val == 0x4D46544E494E4749 else 0


def LoadTex(data,texList):
    return LoadRGBA(data,texList,"")


def LoadRGBA(data, texList, inName):
    bs = NoeBitStream(data)
    W = 256
    H = 256

    if not rapi.getInputName().upper().endswith(".TEX"):
        INNAME = inName
    else:
        INNAME = rapi.getInputName()

    palPath = rapi.getExtensionlessName(INNAME) + ".COL"

    if not os.path.isfile(palPath):
        root = os.path.dirname(INNAME)

        while os.path.basename(root).upper() != "IGNITION":
            parent = os.path.dirname(root)
            if parent == root:
                noesis.doException("IGNITION root folder not found!")
                return 0
            root = parent
        palPath = os.path.join(root, "SYS.COL")

    palData = rapi.loadIntoByteArray(palPath)
    pal = palData[8:8+768]
    palRGBA = bytearray()

    for i in range(256):
        r, g, b = pal[i*3:i*3+3]
        a = 0 if i == 0 else 255
        palRGBA.extend((r, g, b, a))

    PAGE_SIZE = W * H

    for offset in range(0, len(data), PAGE_SIZE):
        i = offset // PAGE_SIZE
        pData = bytearray(data[offset:offset + PAGE_SIZE])
        #some tex have incomplete page (?)
        if len(pData) < PAGE_SIZE:
            if not any(pData):
                break
            pData.extend(bytes(PAGE_SIZE - len(pData)))

        rgba = rapi.imageDecodeRawPal(pData, palRGBA, W, H, 8, "r8g8b8a8")
        texList.append(NoeTexture(
            "page_" + str(i),
            W, H, rgba,
            noesis.NOESISTEX_RGBA32
        ))

    return 1


def LoadMdl(data, mdl_list):
    bs = NoeBitStream(data)
    rapi.rpgCreateContext()
    rapi.rpgSetOption(noesis.RPGOPT_TRIWINDBACKWARD, 1)
    rapi.rpgSetOption(noesis.RPGOPT_SWAPHANDEDNESS, 1)

    mats = []
    matDict = {}
    texDir = rapi.getDirForFilePath(rapi.getInputName())
    texList = []
    bs.readBytes(8)
    MESH_COUNT = bs.readUInt()
    for mi in range(MESH_COUNT):
        vBuf = bytearray()
        uv0Buf = bytearray()
        idxGroups = {}

        ID = bs.readInt()
        x = bs.readInt()
        y = -bs.readInt()
        z = bs.readInt()
        trs = NoeVec3((x, y, z))

        VERT_COUNT = bs.readUInt()
        TRI_COUNT = bs.readUInt()

        verts = []

        for vi in range(VERT_COUNT):
            verts.append(bs.read("3i"))

        for t in range(TRI_COUNT):
            flg = bs.readUShort()
            unk1 = bs.readUShort()
            idcs = bs.read("3I")

            for j in range(3):
                u = bs.readUInt() / 65536.0
                v = bs.readUInt() / 65536.0

                vBuf.extend(struct.pack("<3f", *verts[idcs[j]]))
                uv0Buf.extend(struct.pack("<2f", u, v))

            unk2 = bs.readUShort()
            TEX_IDX = bs.readUShort()
            
            if TEX_IDX not in matDict:
                matName = "mat_" + str(TEX_IDX)
                texName = str(TEX_IDX) + ".tga"
                texPath = os.path.join(texDir, texName)

                tex = rapi.loadTexByHandler(
                    rapi.loadIntoByteArray(texPath), ".tga"
                )

                if tex:
                    tex.name = texName
                    tex.setFlags(noesis.NTEXFLAG_FILTER_NEAREST)
                    texList.append(tex)

                mat = NoeMaterial(matName, texName)
                mats.append(mat)
                matDict[TEX_IDX] = matName

            if TEX_IDX not in idxGroups:
                idxGroups[TEX_IDX] = bytearray()

            idxGroups[TEX_IDX].extend(
                struct.pack("<3I", t * 3, t * 3 + 1, t * 3 + 2)
            )

        rapi.rpgClearBufferBinds()

        tMtx = NoeMat43()
        tMtx[3] = trs
        rapi.rpgSetTransform(tMtx)

        rapi.rpgBindPositionBuffer(vBuf, noesis.RPGEODATA_FLOAT, 12)
        rapi.rpgBindUV1Buffer(uv0Buf, noesis.RPGEODATA_FLOAT, 8)

        for texIdx, iBuf in idxGroups.items():
            rapi.rpgSetName("mesh_" + str(mi))
            rapi.rpgSetMaterial(matDict[texIdx])

            rapi.rpgCommitTriangles(
                iBuf, noesis.RPGEODATA_UINT,
                len(iBuf) // 4, noesis.RPGEO_TRIANGLE, 1
            )

    mdl = rapi.rpgConstructModel()
    mdl.setModelMaterials(NoeModelMaterials(texList, mats))

    rapi.processCommands("-rotate 180 0 180")
    mdl_list.append(mdl)
    return 1


    
def LoadArc(fileName, fileLen, justChecking):
    data = rapi.loadIntoByteArray(fileName)
    bsd  = NoeBitStream(data)
    isCars = os.path.basename(fileName).upper() == "CARS.PLC"
    noesis.logPopup()
    #Header check
    val = bsd.readUInt()
    if not val*20 == len(data)-4:
        return 0

    if justChecking:
        return 1  

    mData = rapi.loadIntoByteArray(rapi.getExtensionlessName(fileName)+".MSH")
    if len(mData) == 0:
        noesis.doException(".MSH file has not been found!!")
    bs = NoeBitStream(mData)
    
    bsd.seek(0)
    FILE_COUNT = bsd.readUInt()
    
    models = {}
    for f in range(FILE_COUNT):
        MESH_OFFSET = bsd.readUInt()*4
        ID = bsd.readInt()
        x = bsd.readInt()
        y = bsd.readInt()
        z = bsd.readInt()
        
        if isCars:
            modelID = ID // 10
            partID = ID % 10
        else:
            modelID = 0
            partID = f
        
        if f+1 != FILE_COUNT:
            NEX = bsd.readUInt()*4
            bsd.seek(-4,NOESEEK_REL)
        else:
            NEX = len(mData)
        SIZE = NEX - MESH_OFFSET
        
        print(f+1,FILE_COUNT,MESH_OFFSET,hex(ID),SIZE)
        
        bs.seek(MESH_OFFSET,NOESEEK_ABS)
        oMdata = bs.readBytes(SIZE)
        bsr = NoeBitStream()
        bsr.writeInt(ID)
        bsr.writeInt(x)
        bsr.writeInt(y)
        bsr.writeInt(z)
        bsr.writeBytes(oMdata)
        
        if modelID not in models:
            models[modelID] = {}
        models[modelID][partID] = bsr.getBuffer(0, bsr.getSize())
        
    outFile = bytearray()
    for modelID, parts in sorted(models.items()):
        bsr = NoeBitStream()
        bsr.writeInt64(0x4D46544E494E4749) # IGNINTFM (Ignition intermediate model format)
        bsr.writeUInt(len(parts))

        for partID in sorted(parts):
            bsr.writeBytes(parts[partID])

        if isCars:
            name = hex(modelID)
        else:
            name = os.path.splitext(os.path.basename(fileName))[0]
        outFile = bsr.getBuffer(0, bsr.getSize())
        rapi.exportArchiveFile(name + ".igmo", outFile)
    noeTexList = []
    mrTexPath = rapi.getExtensionlessName(fileName)+".TEX"
    mrTex = rapi.loadIntoByteArray(mrTexPath)
    LoadRGBA(mrTex,noeTexList,mrTexPath)
    
    for t, tex in enumerate(noeTexList):
        tsOut = rapi.exportArchiveFileGetName(str(t) + ".tga")
        noesis.saveImageRGBA(tsOut, tex)
        print("exported:",tsOut)
        
    
    return 1
    

